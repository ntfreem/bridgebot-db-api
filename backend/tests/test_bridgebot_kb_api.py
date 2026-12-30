# Regression tests for bridgebot-kb-api mounted under <REACT_APP_BACKEND_URL>/api (read-only API, scoped API keys)
import os
import re
from pathlib import Path

import pytest
import requests

def _base():
    url = os.environ.get("REACT_APP_BACKEND_URL")
    if not url:
        for line in Path("/app/frontend/.env").read_text().splitlines():
            if line.startswith("REACT_APP_BACKEND_URL="):
                url = line.split("=", 1)[1].strip()
    return url.rstrip("/") + "/api"

BASE = _base()
EID = "e4ac9b6a-f804-4023-a907-8adc88294fb1"
CID = f"{EID}:1"
RESTRICTED = ["syn-tech-note-0001", "syn-document-0001", "syn-ticket-solution-0001", "syn-ticket-solution-0002", "syn-ticket-solution-0003"]
OTHER_WS = "99999999-0000-4000-8000-000000000000"


def _keys():
    out = {}
    for line in Path("/app/bridgebot-kb-api/.secrets/dev_raw_keys.txt").read_text().splitlines():
        p = line.split()
        if len(p) >= 2:
            out[p[0]] = p[1]
    return out


KEYS = _keys()


def H(name="devfull"):
    return {"X-API-Key": KEYS[name]}


def get(path, key="devfull", **kw):
    return requests.get(f"{BASE}{path}", headers=H(key) if key else {}, timeout=60, **kw)


def post(path, body, key="devfull", **kw):
    return requests.post(f"{BASE}{path}", json=body, headers=H(key) if key else {}, timeout=60, **kw)


def assert_problem(r, status):
    assert r.status_code == status, r.text[:300]
    assert r.headers["content-type"].startswith("application/problem+json")
    j = r.json()
    assert j["status"] == status and "request_id" in j and j["type"].startswith("/errors/")
    low = r.text.lower()
    for leak in ("select ", "postgresql://", "asyncpg", "traceback", "fixture_ro_only_pw"):
        assert leak not in low
    return j


# --- Operational / docs ---
class TestOps:
    def test_health_docs_openapi(self):
        assert get("/v1/health", None).json()["status"] == "ok"
        assert get("/docs", None).status_code == 200
        assert get("/redoc", None).status_code == 200
        spec = get("/openapi.json", None).json()
        assert spec["openapi"].startswith("3.1")
        assert sum(len(v) for v in spec["paths"].values()) == 41

    def test_ready_version(self):
        r = get("/v1/ready", None)
        assert r.status_code == 200 and r.json()["checks"]["database"]
        v = get("/v1/version", None).json()
        assert v["embedding"]["dimensions"] == 384 and v["database"] is not None

    def test_metrics_requires_admin(self):
        assert_problem(get("/metrics", None), 401)
        assert_problem(get("/metrics", "devread"), 403)
        r = get("/metrics", "devfull")
        assert r.status_code == 200 and "# HELP" in r.text


# --- Auth ---
KNOWLEDGE_GETS = ["/v1/entries", f"/v1/entries/{EID}", f"/v1/entries/{EID}/parts", f"/v1/entries/{EID}/reconstruct",
                  f"/v1/entries/{EID}/provenance", "/v1/chunks", f"/v1/chunks/{CID}", f"/v1/chunks/{CID}/provenance",
                  "/v1/faqs", "/v1/technical-notes", "/v1/cips/30", f"/v1/chunks/{CID}/similar", f"/v1/entries/{EID}/related",
                  "/v1/capabilities", "/v1/search-methods", "/v1/vector-spaces", "/v1/categories", "/v1/tags", "/v1/sources",
                  "/v1/sources/cips.cardano.org", "/v1/schema", "/v1/stats", "/v1/coverage", "/v1/quality", "/v1/freshness", "/v1/export"]


class TestAuth:
    @pytest.mark.parametrize("path", KNOWLEDGE_GETS)
    def test_no_key_and_bad_key_401(self, path):
        assert_problem(get(path, None), 401)
        r = requests.get(f"{BASE}{path}", headers={"X-API-Key": "ckb_devfull_wrongsecret"}, timeout=30)
        assert_problem(r, 401)

    def test_post_routes_401(self):
        for p in ["/v1/search", "/v1/search/bm25", "/v1/search/vector", "/v1/search/batch", "/v1/entries/batch", "/v1/chunks/batch"]:
            assert_problem(post(p, {"query": "x"}, None), 401)

    def test_bearer_works(self):
        r = requests.get(f"{BASE}/v1/entries/{EID}", headers={"Authorization": f"Bearer {KEYS['devread']}"}, timeout=30)
        assert r.status_code == 200 and r.json()["data"]["entry_id"] == EID

    def test_noread_key_forbidden(self):
        assert_problem(get("/v1/entries", "devnoread"), 403)


# --- Scopes / data classes ---
class TestScopes:
    @pytest.mark.parametrize("eid", RESTRICTED)
    def test_devread_404_devfull_200(self, eid):
        assert_problem(get(f"/v1/entries/{eid}", "devread"), 404)
        assert get(f"/v1/entries/{eid}", "devfull").status_code == 200

    def test_devinternal_sees_tech_not_tickets(self):
        assert get("/v1/entries/syn-tech-note-0001", "devinternal").status_code == 200
        assert_problem(get("/v1/entries/syn-ticket-solution-0001", "devinternal"), 404)

    def test_stats_counts(self):
        full = get("/v1/stats", "devfull").json()["data"]["totals"]
        read = get("/v1/stats", "devread").json()["data"]["totals"]
        assert full["entries"] == 207 and full["parts"] == 2715
        assert read["entries"] == 201

    def test_restricted_absent_from_search_and_lists(self):
        for q in ["ticket solution", "tech note", "uploaded document"]:
            for m in ["bm25", "hybrid"]:
                d = post("/v1/search", {"query": q, "method": m, "limit": 50}, "devread").json()["data"]
                assert not any(h["entry_id"].startswith("syn-") for h in d)
        b = post("/v1/entries/batch", {"ids": RESTRICTED + [EID]}, "devread").json()
        assert [e["entry_id"] for e in b["data"]] == [EID] and b["missing"] == RESTRICTED
        assert get("/v1/technical-notes", "devread").json()["data"] == []
        assert len(get("/v1/technical-notes", "devfull").json()["data"]) == 2
        kinds = {k["kind"] for k in get("/v1/stats", "devread").json()["data"]["by_kind"]}
        assert kinds <= {"url", "faq"}

    def test_export_scope(self):
        assert_problem(get("/v1/export", "devread"), 403)
        assert_problem(get("/v1/export", "devinternal"), 403)


# --- Workspace isolation ---
class TestWorkspace:
    def test_devother_sees_nothing(self):
        assert get("/v1/stats", "devother").json()["data"]["totals"]["entries"] == 0
        assert get("/v1/entries", "devother").json()["data"] == []
        assert_problem(get(f"/v1/entries/{EID}", "devother"), 404)
        assert post("/v1/search", {"query": "DRep", "method": "bm25"}, "devother").json()["data"] == []

    def test_instance_not_granted_403(self):
        assert_problem(get(f"/v1/entries?instance_id={OTHER_WS}", "devfull"), 403)
        assert get("/v1/entries?instance_id=11111111-2222-4333-8444-555555555555", "devfull").status_code == 200


# --- Resources ---
class TestResources:
    def test_list_filters(self):
        d = get("/v1/entries", params={"type": "faq", "limit": 100}).json()["data"]
        assert len(d) == 36 and all(e["type"] == "faq" for e in d)  # 33 faq + 3 ticket solutions stored as type=faq
        assert len(get("/v1/entries", "devread", params={"type": "faq", "limit": 100}).json()["data"]) == 33
        d = get("/v1/entries", params={"kind": "ticket_solution"}).json()["data"]
        assert len(d) == 3
        d = get("/v1/entries", params={"domain": "cips.cardano.org", "limit": 100}).json()["data"]
        assert d and all(e["provenance"]["domain"] == "cips.cardano.org" for e in d)
        d = get("/v1/entries", params={"min_priority": 2, "limit": 100}).json()["data"]
        assert all(e["metadata"]["priority"] >= 2 for e in d)
        d = get("/v1/entries", params={"is_active": "false"}).json()["data"]
        assert d and all(e["metadata"]["is_active"] is False for e in d)
        d = get("/v1/entries", params={"title_contains": "CIP-0030"}).json()["data"]
        assert any(e["entry_id"] == EID for e in d)
        d = get("/v1/entries", params={"canonical_url": "https://cips.cardano.org/cip/CIP-0030"}).json()["data"]
        assert [e["entry_id"] for e in d] == [EID]
        d = get("/v1/entries", params={"created_since": "2100-01-01T00:00:00Z"}).json()["data"]
        assert d == []
        cat = get("/v1/categories").json()["data"]
        c = next(x for x in cat if x.get("category"))
        d = get("/v1/entries", params={"category": c["category"], "limit": 100}).json()["data"]
        assert d and all(e["metadata"]["category"] == c["category"] for e in d)
        tag = get("/v1/tags").json()["data"][0]["tag"]
        d = get("/v1/entries", params={"tag": tag, "limit": 100}).json()["data"]
        assert d and all(tag in e["metadata"]["tags"] for e in d)

    def test_sort_and_pagination(self):
        d = get("/v1/entries", params={"sort": "title", "order": "asc", "limit": 50}).json()["data"]
        titles = [e["title"] for e in d]
        assert len(titles) == 50
        p1 = get("/v1/entries", params={"limit": 100}).json()
        p2 = get("/v1/entries", params={"limit": 100, "cursor": p1["page"]["next_cursor"]}).json()
        p3 = get("/v1/entries", params={"limit": 100, "cursor": p2["page"]["next_cursor"]}).json()
        ids = [e["entry_id"] for p in (p1, p2, p3) for e in p["data"]]
        assert len(ids) == 207 and len(set(ids)) == 207 and p3["page"]["next_cursor"] is None
        r = get("/v1/entries", params={"limit": 101})
        assert r.status_code in (400, 413, 422), r.status_code
        assert_problem(r, r.status_code)

    def test_bad_cursor(self):
        r = get("/v1/entries", params={"cursor": "garbage"})
        assert r.status_code in (400, 422)
        assert_problem(r, r.status_code)

    def test_fields(self):
        e = get(f"/v1/entries/{EID}", params={"fields": "identifiers"}).json()["data"]
        assert e.get("content") is None and e.get("metadata") is None
        e = get(f"/v1/entries/{EID}", params={"fields": "identifiers,content"}).json()["data"]
        assert e["content"] and len(e["content"]) == 31327

    def test_parts_reconstruct(self):
        parts = get(f"/v1/entries/{EID}/parts").json()["data"]
        assert len(parts) == 45 and [p["part"] for p in parts] == list(range(1, 46))
        r = get(f"/v1/entries/{EID}/reconstruct").json()["data"]
        assert r["complete"] is True and r["parts_present"] == 45 and r["reconstructed_from_parts_matches"] is True

    def test_chunks(self):
        c = get(f"/v1/chunks/{CID}", params={"include_embedding": "true"}).json()["data"]
        assert len(c["embedding"]) == 384 and all(isinstance(x, float) for x in c["embedding"])
        lst = get("/v1/chunks", params={"limit": 5}).json()
        assert len(lst["data"]) == 5 and lst["page"]["next_cursor"]
        b = post("/v1/chunks/batch", {"ids": [CID, f"{EID}:2", "nope:1", "syn-ticket-solution-0001:1"]}, "devread").json()
        assert [x["chunk_id"] for x in b["data"]] == [CID, f"{EID}:2"] and "nope:1" in b["missing"]
        assert_problem(get("/v1/chunks/syn-ticket-solution-0001:1", "devread"), 404)

    def test_faqs_cip(self):
        assert len(get("/v1/faqs").json()["data"]) == 33
        for n in ["30", "0030", "CIP-30"]:
            d = get(f"/v1/cips/{n}").json()["data"]
            assert any(e["entry_id"] == EID for e in d)
        assert_problem(get("/v1/cips/abc"), 400 if get("/v1/cips/abc").status_code == 400 else 422)
        assert_problem(get("/v1/cips/9999"), 404)


# --- Search ---
class TestSearch:
    @pytest.mark.parametrize("method", ["hybrid", "bm25", "semantic", "phrase", "code"])
    def test_unified_methods(self, method):
        q = {"code": "cardano cli transaction build", "phrase": "plutus v3"}.get(method, "What is a DRep?")
        j = post("/v1/search", {"query": q, "method": method, "limit": 5}).json()
        assert j["meta"]["search_method"] == method
        assert j["data"], method
        assert [h["rank"] for h in j["data"]] == list(range(1, len(j["data"]) + 1))

    def test_hybrid_score_formula(self):
        d = post("/v1/search/hybrid", {"query": "How do I register as a DRep?", "limit": 10}).json()["data"]
        for h in d:
            s = h["scores"]
            assert abs(s["hybrid"] - s["rrf"] * (1 + 0.1 * (h["priority"] or 0))) < 1e-9
        assert [h["scores"]["hybrid"] for h in d] == sorted([h["scores"]["hybrid"] for h in d], reverse=True)

    def test_dedicated_endpoints(self):
        assert post("/v1/search/bm25", {"query": "DRep vote delegation", "limit": 5}).json()["data"][0]["scores"]["bm25"] > 0
        s = post("/v1/search/semantic", {"query": "stake pool rewards", "limit": 5}).json()["data"]
        assert s and all(h["scores"]["similarity"] >= 0.52 for h in s)
        e = post("/v1/search/exact", {"query": "CIP-0030 | Cardano dApp-Wallet Web Bridge", "match": "equals", "field": "title"}).json()["data"]
        assert e and e[0]["entry_id"] == EID and e[0]["level"] == "entry"
        assert post("/v1/search/phrase", {"query": "plutus v3", "limit": 5}).json()["data"]
        assert post("/v1/search/code", {"query": "cardano cli transaction build", "limit": 5}).json()["data"]
        idf = post("/v1/search", {"query": "CIP-30", "method": "identifier", "limit": 5}).json()
        assert idf["meta"]["search_method"] == "identifier"

    def test_vector_and_batch(self):
        vec = get(f"/v1/chunks/{CID}", params={"include_embedding": "true"}).json()["data"]["embedding"]
        d = post("/v1/search/vector", {"vector": vec, "limit": 3}).json()["data"]
        assert d[0]["chunk_id"] == CID and d[0]["scores"]["similarity"] > 0.99
        for bad in [{"vector": vec[:383]}, {"vector": [0.0] * 384}, {"vector": vec, "vector_space": "VS-2"}]:
            assert_problem(post("/v1/search/vector", bad), 422)
        b = post("/v1/search/batch", {"searches": [{"query": "DRep", "method": "bm25", "limit": 2}, {"query": "the a", "method": "phrase"}]}).json()
        assert b["data"][0]["ok"] is True and len(b["data"]) == 2

    def test_filters_inside_candidates(self):
        d = post("/v1/search", {"query": "wallet connector", "method": "bm25", "filters": {"domain": "cips.cardano.org"}, "limit": 20}).json()["data"]
        assert d and all(h["entry_id"] for h in d)
        d = post("/v1/search", {"query": "What is a DRep?", "filters": {"types": ["faq"]}, "limit": 10}).json()["data"]
        assert all(h["type"] == "faq" for h in d)

    def test_validation_422(self):
        for body in [{"query": ""}, {"query": "x", "limit": 51}, {"query": "x", "bogus": 1}, {"query": "x", "method": "nope"}]:
            assert_problem(post("/v1/search", body), 422)

    def test_body_too_large_413(self):
        assert_problem(post("/v1/search", {"query": "x" * 17000}), 413)


# --- Similarity ---
class TestSimilarity:
    def test_similar_excludes_anchor(self):
        d = get(f"/v1/chunks/{CID}/similar", params={"limit": 10}).json()["data"]
        assert d and all(h["entry_id"] != EID for h in d)

    def test_related_excludes_anchor(self):
        d = get(f"/v1/entries/{EID}/related", params={"limit": 10}).json()["data"]
        assert d and all(x["entry_id"] != EID for x in d)
        assert all(not x["entry_id"].startswith("syn-") for x in get(f"/v1/entries/{EID}/related", "devread", params={"limit": 50}).json()["data"])


# --- Provenance / discovery / statistics ---
class TestDiscovery:
    def test_provenance(self):
        p = get(f"/v1/entries/{EID}/provenance").json()["data"]
        assert p["domain"] == "cips.cardano.org"
        assert get(f"/v1/chunks/{CID}/provenance").json()["data"]["level"] == "inherited_from_entry"

    def test_discovery_endpoints(self):
        assert len(get("/v1/capabilities").json()["data"]) == 66
        assert get("/v1/sources").json()["data"]
        s = get("/v1/sources/cips.cardano.org").json()["data"]
        assert s["domain"] == "cips.cardano.org" and s["entries"]
        assert_problem(get("/v1/sources/nope.example"), 404)
        for p in ["/v1/freshness", "/v1/categories", "/v1/tags", "/v1/vector-spaces", "/v1/search-methods", "/v1/schema", "/v1/coverage", "/v1/quality"]:
            r = get(p)
            assert r.status_code == 200, (p, r.text[:200])
        for by in ["kind", "category", "domain"]:
            assert get("/v1/freshness", params={"by": by}).status_code == 200

    def test_tags_scope_filtered(self):
        full = {t["tag"] for t in get("/v1/tags", params={"limit": 1000}).json()["data"]}
        read = {t["tag"] for t in get("/v1/tags", "devread", params={"limit": 1000}).json()["data"]}
        assert not any("zendesk" in t for t in read)
        assert read <= full

    def test_export(self):
        r = get("/v1/export", params={"limit": 100})
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
        assert len(r.text.strip().splitlines()) == 100 and r.headers.get("X-Next-Cursor")
        r2 = get("/v1/export", params={"limit": 100, "cursor": r.headers["X-Next-Cursor"]})
        r3 = get("/v1/export", params={"limit": 100, "cursor": r2.headers["X-Next-Cursor"]})
        total = sum(len(x.text.strip().splitlines()) for x in (r, r2, r3))
        assert total == 207 and not r3.headers.get("X-Next-Cursor")
        c = get("/v1/export", params={"format": "csv", "limit": 5})
        assert c.headers["content-type"].startswith("text/csv") and c.text.startswith("entry_id,")
        bb = get("/v1/export", params={"format": "bridgebot_v1", "limit": 5})
        assert isinstance(bb.json(), list)
        assert_problem(get("/v1/export", params={"cursor": "%%%bad"}), 400 if get("/v1/export", params={"cursor": "%%%bad"}).status_code == 400 else 422)
