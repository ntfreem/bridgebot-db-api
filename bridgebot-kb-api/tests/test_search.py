import json
import re
from pathlib import Path

import pytest

from tests.conftest import SAMPLE, SNAP, h

pytestmark = pytest.mark.asyncio
S = SAMPLE["id"]
HAND = Path(__import__("os").environ.get("KB_HANDOVER_DIR", "/nonexistent"))
READ_IDS = SNAP.ids("read")


def ids(r):
    return [x["chunk_id"] or x["entry_id"] for x in r.json()["data"]]


def visible_to_read(r):
    return all(x["entry_id"] in READ_IDS and x["data_class"] in ("public_web", "org_faq") for x in r.json()["data"])


async def test_hybrid_default(client):
    r = await client.post("/v1/search", json={"query": "What is a DRep?", "limit": 5}, headers=h("read"))
    assert r.status_code == 200
    body = r.json()
    assert body["meta"]["search_method"] == "hybrid" and body["meta"]["profile"] == "bridgebot" and body["meta"]["bm25_query"] == "DRep"
    assert body["data"], "no hybrid results for 'What is a DRep?'"
    top = body["data"][0]
    assert top["rank"] == 1 and top["level"] == "chunk"
    s = top["scores"]
    assert s["hybrid"] == pytest.approx(s["rrf"] * (1 + 0.1 * top["priority"]))
    assert s["rrf"] <= 2 / 61 + 1e-9 and (s["bm25_rank"] or s["vector_rank"])
    assert all(a["scores"]["hybrid"] >= b["scores"]["hybrid"] for a, b in zip(body["data"], body["data"][1:]))
    assert visible_to_read(r)


async def test_method_endpoints_agree_with_unified(client):
    for method, path in (("bm25", "/v1/search/bm25"), ("semantic", "/v1/search/semantic"), ("hybrid", "/v1/search/hybrid"),
                         ("phrase", "/v1/search/phrase"), ("code", "/v1/search/code")):
        a = await client.post("/v1/search", json={"query": "plutus v3", "method": method, "limit": 8}, headers=h("read"))
        b = await client.post(path, json={"query": "plutus v3", "limit": 8}, headers=h("read"))
        assert a.status_code == b.status_code == 200, method
        assert ids(a) == ids(b), method


async def test_bm25_options(client):
    r = await client.post("/v1/search/bm25", json={"query": "DRep vote delegation", "limit": 10, "snippet": True}, headers=h("read"))
    d = r.json()["data"]
    assert d and all(x["scores"]["bm25"] > 0 for x in d) and "<b>" in (d[0]["snippet"] or "")
    assert [x["scores"]["bm25_rank"] for x in d] == list(range(1, len(d) + 1))
    r_or = await client.post("/v1/search/bm25", json={"query": "CIP 1694", "limit": 50}, headers=h("read"))
    r_and = await client.post("/v1/search/bm25", json={"query": "CIP 1694", "operator": "and", "limit": 50}, headers=h("read"))
    assert r_and.status_code == 200 and 0 < len(r_and.json()["data"]) <= len(r_or.json()["data"])
    fz = await client.post("/v1/search/bm25", json={"query": "delegaton", "fuzzy": True, "limit": 10}, headers=h("read"))
    assert fz.json()["data"]
    empty = await client.post("/v1/search/bm25", json={"query": "the and of"}, headers=h("read"))
    assert empty.status_code == 200 and empty.json()["data"] == [] and empty.json()["meta"]["notes"]


async def test_semantic_and_floor(client):
    r = await client.post("/v1/search/semantic", json={"query": "How do I mint an NFT", "limit": 10}, headers=h("read"))
    d = r.json()["data"]
    assert d and all(x["scores"]["similarity"] >= 0.52 for x in d)
    assert all(x["scores"]["distance"] == pytest.approx(1 - x["scores"]["similarity"]) for x in d)
    hi = await client.post("/v1/search/semantic", json={"query": "best pizza recipe in Naples", "min_similarity": 0.99}, headers=h("read"))
    assert hi.json()["data"] == []


async def test_vector_search_and_validation(client):
    c = (await client.get(f"/v1/chunks/{S}:1", params={"include_embedding": "true"}, headers=h("read"))).json()["data"]
    r = await client.post("/v1/search/vector", json={"vector": c["embedding"], "limit": 3}, headers=h("read"))
    d = r.json()["data"]
    assert d[0]["scores"]["similarity"] == pytest.approx(1.0, abs=1e-4)
    assert f"{S}:1" in {x["chunk_id"] for x in d if x["scores"]["similarity"] == pytest.approx(1.0, abs=1e-4)}
    for bad, code in (({"vector": [0.1] * 383}, 422), ({"vector": [0.0] * 384}, 422), ({"vector": c["embedding"], "vector_space": "VS-2"}, 422)):
        r = await client.post("/v1/search/vector", json=bad, headers=h("read"))
        assert r.status_code == code and r.json()["type"] == "/errors/incompatible-vector"
    r = await client.post("/v1/search/vector", content='{"vector": [NaN' + ", 0.1" * 383 + "]}", headers={**h("read"), "Content-Type": "application/json"})
    assert r.status_code == 422


async def test_vector_filtered(client):
    other_domains = sorted({e["domain"] for e in SNAP.visible("read") if e["domain"] and e["domain"] != SAMPLE["domain"] and e["n_embedded"]})
    if not other_domains:
        pytest.skip("only one public source domain")
    dom = other_domains[0]
    c = (await client.get(f"/v1/chunks/{S}:1", params={"include_embedding": "true"}, headers=h("read"))).json()["data"]
    r = await client.post("/v1/search/vector", json={"vector": c["embedding"], "limit": 10, "min_similarity": -1, "filters": {"domain": dom}},
                          headers=h("read"))
    assert r.json()["data"] and all(x["provenance"]["domain"] == dom for x in r.json()["data"])


async def test_exact_phrase_identifier_code(client):
    r = await client.post("/v1/search/exact", json={"query": SAMPLE["title"], "match": "equals", "field": "title"}, headers=h("read"))
    assert S in [x["entry_id"] for x in r.json()["data"]] and r.json()["data"][0]["level"] == "entry"
    assert all(x["title"] == SAMPLE["title"] for x in r.json()["data"])
    r = await client.post("/v1/search/exact", json={"query": SAMPLE["url"], "match": "equals", "field": "url"}, headers=h("read"))
    assert [x["entry_id"] for x in r.json()["data"]] == [S]

    cli_hits = SNAP.substring_hits["cardano-cli"] & READ_IDS
    r = await client.post("/v1/search/exact", json={"query": "cardano-cli", "limit": 50}, headers=h("read"))
    assert bool(r.json()["data"]) == bool(cli_hits) and all("cardano-cli" in x["content"] for x in r.json()["data"])
    if cli_hits:
        r_cs = await client.post("/v1/search/exact", json={"query": "CARDANO-CLI", "limit": 5}, headers=h("read"))
        r_ci = await client.post("/v1/search/exact", json={"query": "CARDANO-CLI", "match": "substring_ci", "limit": 5}, headers=h("read"))
        assert all("CARDANO-CLI" in x["content"] for x in r_cs.json()["data"]) and r_ci.json()["data"]
    assert (await client.post("/v1/search/exact", json={"query": "x", "match": "equals", "field": "content"}, headers=h("read"))).status_code == 400
    r = await client.post("/v1/search/exact", json={"query": f"{S}:2", "field": "chunk_id"}, headers=h("read"))
    assert ids(r) == [f"{S}:2"]

    r = await client.post("/v1/search/phrase", json={"query": "plutus v3", "limit": 50}, headers=h("read"))
    assert r.status_code == 200 and all(re.search(r"plutus\W+v3", x["content"], re.I) for x in r.json()["data"])

    gov = SNAP.substring_hits["govActionDeposit"] & READ_IDS
    r = await client.post("/v1/search", json={"query": "govActionDeposit", "method": "identifier", "limit": 10}, headers=h("read"))
    assert r.status_code == 200 and bool(r.json()["data"]) == bool(gov)
    r = await client.post("/v1/search", json={"query": "CIP-30", "method": "identifier", "limit": 5}, headers=h("read"))
    assert r.status_code == 200 and r.json()["meta"]["notes"]
    r = await client.post("/v1/search/code", json={"query": "cardano cli transaction build", "limit": 10}, headers=h("read"))
    d = r.json()["data"]
    assert d and all(("```" in x["content"]) or ("--" in x["content"]) for x in d)


async def test_search_validation(client):
    for body in ({"query": ""}, {"query": "x" * 1001}, {"query": "x", "limit": 51}, {"query": "x", "candidates": 101},
                 {"query": "x", "method": "rerank"}, {"query": "x", "unknown": 1}, {"query": "x", "filters": {"bogus": 1}},
                 {"query": "a\u0000b"}, {"query": "x", "filters": {"types": ["bogus"]}}):
        r = await client.post("/v1/search", json=body, headers=h("read"))
        assert r.status_code == 422, body
        assert r.json()["type"] == "/errors/validation-error"


async def test_search_filters_inside_candidates(client):
    dom = SAMPLE["domain"]
    r = await client.post("/v1/search/hybrid", json={"query": "wallet", "limit": 20, "filters": {"domain": dom}}, headers=h("read"))
    d = r.json()["data"]
    assert d and all(x["provenance"]["domain"] == dom for x in d)
    r = await client.post("/v1/search/bm25", json={"query": "stake pool", "limit": 10, "filters": {"group": "urls"}}, headers=h("full"))
    assert all(x["type"] == "url" and x["kind"] == "url" for x in r.json()["data"])
    word = next(w for w in re.findall(r"[A-Za-z]{5,}", SAMPLE["title"]) if w.lower() not in {"cardano"})
    r = await client.post("/v1/search/bm25", json={"query": word, "limit": 50, "filters": {"entry_ids": [S]}}, headers=h("read"))
    assert r.json()["data"] and all(x["entry_id"] == S for x in r.json()["data"])


async def test_empty_results(client):
    r = await client.post("/v1/search/bm25", json={"query": "zzqqxxnonexistentterm"}, headers=h("read"))
    assert r.status_code == 200 and r.json()["data"] == []


async def test_deterministic_profile(client):
    a = await client.post("/v1/search/bm25", json={"query": "keys", "limit": 40, "profile": "deterministic"}, headers=h("read"))
    b = await client.post("/v1/search/bm25", json={"query": "keys", "limit": 40, "profile": "deterministic"}, headers=h("read"))
    assert ids(a) == ids(b)
    d = a.json()["data"]
    for x, y in zip(d, d[1:]):
        assert x["scores"]["bm25"] > y["scores"]["bm25"] or (x["scores"]["bm25"] == y["scores"]["bm25"] and x["chunk_id"] < y["chunk_id"])


async def test_batch_search(client):
    r = await client.post("/v1/search/batch", json={"searches": [{"query": "DRep", "method": "bm25", "limit": 2},
                                                                 {"query": "x", "method": "exact", "exact_match": "equals", "exact_field": "content"}]},
                          headers=h("read"))
    d = r.json()["data"]
    assert d[0]["ok"] and len(d[0]["result"]["data"]) == 2 and not d[1]["ok"] and d[1]["error"]["status"] == 400
    assert (await client.post("/v1/search/batch", json={"searches": [{"query": "a"}] * 11}, headers=h("read"))).status_code == 422


async def test_similar_and_related(client):
    r = await client.get(f"/v1/chunks/{S}:1/similar", params={"limit": 5}, headers=h("read"))
    d = r.json()["data"]
    assert d and len(d) <= 5 and all(x["entry_id"] != S for x in d)
    assert all(a["scores"]["similarity"] >= b["scores"]["similarity"] for a, b in zip(d, d[1:]))
    r = await client.get(f"/v1/entries/{S}/related", params={"limit": 5}, headers=h("read"))
    d = r.json()["data"]
    assert d and len(d) <= 5 and all(x["entry_id"] != S and x["title"] for x in d)
    assert (await client.get("/v1/chunks/nope:1/similar", headers=h("read"))).status_code == 404
    assert (await client.get("/v1/entries/nope/related", headers=h("read"))).status_code == 404


@pytest.mark.skipif(not (HAND / "benchmarks").exists(), reason="KB_HANDOVER_DIR not set (parity fixtures are for the handover fixture DB)")
async def test_parity_with_production_expectations(client):
    """API BM25/vector/hybrid top-10 vs the production-derived fixture expectations (handover parity fixtures)."""
    cases = json.loads((HAND / "benchmarks" / "RETRIEVAL_PARITY_FIXTURES.json").read_text())["cases"]
    overlaps = {"bm25": [], "vector": [], "hybrid": []}
    for case in cases[:20]:
        for m, path in (("bm25", "/v1/search/bm25"), ("vector", "/v1/search/semantic"), ("hybrid", "/v1/search/hybrid")):
            r = await client.post(path, json={"query": case["query"], "limit": 40, "fields": ["identifiers"]}, headers=h("full"))
            got = [x["chunk_id"] for x in r.json()["data"] if not x["chunk_id"].startswith("syn-")][:10]
            want = [x["id"] for x in case["fixture_expected"][m]][:10]
            if want:
                overlaps[m].append(len(set(got) & set(want)) / len(want))
    for m, xs in overlaps.items():
        assert sum(xs) / len(xs) >= 0.9, m
