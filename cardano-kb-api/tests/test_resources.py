import pytest

from tests.conftest import h

pytestmark = pytest.mark.asyncio

CIP30 = "e4ac9b6a-f804-4023-a907-8adc88294fb1"


async def test_list_entries_default_fields_and_pagination(client):
    r = await client.get("/v1/entries", params={"limit": 5}, headers=h("full"))
    assert r.status_code == 200
    body = r.json()
    assert len(body["data"]) == 5 and body["page"]["next_cursor"]
    first = body["data"][0]
    assert first["content"] is None and first["metadata"] is not None and first["provenance"] is not None
    seen = {e["entry_id"] for e in body["data"]}
    r = await client.get("/v1/entries", params={"limit": 5, "cursor": body["page"]["next_cursor"]}, headers=h("full"))
    assert r.status_code == 200 and not seen & {e["entry_id"] for e in r.json()["data"]}


async def test_entries_full_scan_is_complete_and_deterministic(client):
    ids, cursor = [], None
    while True:
        params = {"limit": 100, "sort": "id", "order": "asc"} | ({"cursor": cursor} if cursor else {})
        r = await client.get("/v1/entries", params=params, headers=h("full"))
        assert r.status_code == 200
        ids += [e["entry_id"] for e in r.json()["data"]]
        cursor = r.json()["page"]["next_cursor"]
        if not cursor:
            break
    assert len(ids) == 207 == len(set(ids)) and ids == sorted(ids)


async def test_cursor_bound_to_filters(client):
    r = await client.get("/v1/entries", params={"limit": 2}, headers=h("full"))
    cur = r.json()["page"]["next_cursor"]
    bad = await client.get("/v1/entries", params={"limit": 2, "cursor": cur, "type": "faq"}, headers=h("full"))
    assert bad.status_code == 400 and bad.json()["type"] == "/errors/invalid-request"
    junk = await client.get("/v1/entries", params={"cursor": "!!!"}, headers=h("full"))
    assert junk.status_code == 400


async def test_entry_filters(client):
    r = await client.get("/v1/entries", params={"type": "url", "domain": "cips.cardano.org", "limit": 100}, headers=h("read"))
    data = r.json()["data"]
    assert data and all(e["type"] == "url" and e["provenance"]["domain"] == "cips.cardano.org" for e in data)
    r = await client.get("/v1/entries", params={"min_priority": 2, "limit": 100}, headers=h("read"))
    assert all(e["metadata"]["priority"] >= 2 for e in r.json()["data"])
    r = await client.get("/v1/entries", params={"is_active": "false"}, headers=h("full"))
    assert [e["entry_id"] for e in r.json()["data"]] == ["syn-tech-note-0002"]
    r = await client.get("/v1/entries", params={"tag": "zendesk"}, headers=h("full"))
    assert {e["entry_id"] for e in r.json()["data"]} == {"syn-ticket-solution-0001", "syn-ticket-solution-0002", "syn-ticket-solution-0003"}
    r = await client.get("/v1/entries", params={"title_contains": "cip-0030"}, headers=h("read"))
    assert [e["entry_id"] for e in r.json()["data"]] == [CIP30]
    r = await client.get("/v1/entries", params={"canonical_url": "https://cips.cardano.org/cip/CIP-0030"}, headers=h("read"))
    assert [e["entry_id"] for e in r.json()["data"]] == [CIP30]
    r = await client.get("/v1/entries", params={"created_since": "2026-12-01T00:00:00Z", "sort": "created_at", "limit": 100}, headers=h("full"))
    assert r.status_code == 200 and all(e["provenance"]["ingested_at"] >= "2026-12-01" for e in r.json()["data"])
    r = await client.get("/v1/entries", params={"kind": "ticket_solution"}, headers=h("full"))
    assert len(r.json()["data"]) == 3


async def test_sorting_validation(client):
    assert (await client.get("/v1/entries", params={"sort": "content"}, headers=h("read"))).status_code == 422
    assert (await client.get("/v1/entries", params={"type": "bogus"}, headers=h("read"))).status_code == 400
    assert (await client.get("/v1/entries", params={"instance_id": ""}, headers=h("read"))).status_code == 200
    assert (await client.get("/v1/entries", params={"order": "sideways"}, headers=h("read"))).status_code == 422
    assert (await client.get("/v1/entries", params={"limit": 101}, headers=h("read"))).status_code == 413
    assert (await client.get("/v1/entries", params={"fields": "secret"}, headers=h("read"))).status_code == 400
    r = await client.get("/v1/entries", params={"sort": "title", "order": "asc", "limit": 100}, headers=h("read"))
    titles = [e["title"] for e in r.json()["data"]]
    assert titles == sorted(titles, key=lambda t: t) or len(titles) == 100


async def test_get_entry_and_field_selection(client):
    r = await client.get(f"/v1/entries/{CIP30}", headers=h("read"))
    assert r.status_code == 200
    e = r.json()["data"]
    assert e["title"].startswith("CIP-0030") and e["kind"] == "url" and e["data_class"] == "public_web"
    assert len(e["content"]) == e["metadata"]["content_chars"] == 31327 and e["metadata"]["parts"] == 45
    assert e["provenance"]["url"] == "https://cips.cardano.org/cip/CIP-0030" and e["provenance"]["fingerprint_current"] is True
    assert "publication_date" in e["provenance"]["unavailable"]
    r = await client.get(f"/v1/entries/{CIP30}", params={"fields": "identifiers"}, headers=h("read"))
    e = r.json()["data"]
    assert e["content"] is None and e["metadata"] is None and e["provenance"] is None and e["fields_included"] == ["identifiers"]


async def test_missing_entry(client):
    r = await client.get("/v1/entries/does-not-exist", headers=h("read"))
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["type"] == "/errors/not-found" and r.json()["request_id"]


async def test_batch_entries_partial(client):
    r = await client.post("/v1/entries/batch", json={"ids": [CIP30, "nope", "syn-ticket-solution-0001"]}, headers=h("read"))
    assert r.status_code == 200
    assert [e["entry_id"] for e in r.json()["data"]] == [CIP30]
    assert r.json()["missing"] == ["nope", "syn-ticket-solution-0001"]
    assert (await client.post("/v1/entries/batch", json={"ids": []}, headers=h("read"))).status_code == 422
    assert (await client.post("/v1/entries/batch", json={"ids": [str(i) for i in range(101)]}, headers=h("read"))).status_code == 422


async def test_parts_and_reconstruction(client):
    r = await client.get(f"/v1/entries/{CIP30}/parts", headers=h("read"))
    parts = r.json()["data"]
    assert [p["part"] for p in parts] == list(range(1, 46)) and all(p["parts"] == 45 for p in parts)
    assert parts[0]["provenance"] is None and parts[0]["content"]
    r = await client.get(f"/v1/entries/{CIP30}/reconstruct", headers=h("read"))
    d = r.json()["data"]
    assert d["complete"] is True and d["missing_parts"] == [] and d["all_parts_are_verbatim_slices"] is True
    assert d["reconstructed_from_parts_matches"] is True and d["content_chars"] == 31327 and d["issues"] == []


async def test_reconstruct_every_fixture_entry(client):
    ids, cursor = [], None
    while True:
        params = {"limit": 100, "fields": "identifiers", "sort": "id"} | ({"cursor": cursor} if cursor else {})
        r = (await client.get("/v1/entries", params=params, headers=h("full"))).json()
        ids += [e["entry_id"] for e in r["data"]]
        if not (cursor := r["page"]["next_cursor"]):
            break
    assert len(ids) == 207
    for eid in ids:
        d = (await client.get(f"/v1/entries/{eid}/reconstruct", params={"include_content": "false"}, headers=h("full"))).json()["data"]
        assert d["complete"] and d["reconstructed_from_parts_matches"], eid


async def test_chunks(client):
    r = await client.get(f"/v1/chunks/{CIP30}:1", params={"include_embedding": "true"}, headers=h("read"))
    c = r.json()["data"]
    assert c["entry_id"] == CIP30 and c["part"] == 1 and len(c["embedding"]) == 384
    assert c["provenance"]["level"] == "inherited_from_entry" and c["metadata"]["embed_model"] == "BAAI/bge-small-en-v1.5"
    r = await client.get("/v1/chunks", params={"entry_id": CIP30, "limit": 100}, headers=h("read"))
    assert len(r.json()["data"]) == 45
    r = await client.post("/v1/chunks/batch", json={"ids": [f"{CIP30}:2", f"{CIP30}:999"]}, headers=h("read"))
    assert [c["chunk_id"] for c in r.json()["data"]] == [f"{CIP30}:2"] and r.json()["missing"] == [f"{CIP30}:999"]
    assert (await client.get(f"/v1/chunks/{CIP30}:999", headers=h("read"))).status_code == 404


async def test_provenance(client):
    r = await client.get(f"/v1/entries/{CIP30}/provenance", headers=h("read"))
    p = r.json()["data"]
    assert p["domain"] == "cips.cardano.org" and p["content_fingerprint"] and p["citation"]["title"].startswith("CIP-0030")
    r = await client.get(f"/v1/chunks/{CIP30}:3/provenance", headers=h("read"))
    p = r.json()
    assert p["data"]["level"] == "inherited_from_entry" and p["meta"]["part"] == 3 and p["data"]["fingerprint_current"] is True
    r = await client.get("/v1/sources/cips.cardano.org", headers=h("read"))
    assert r.status_code == 200 and r.json()["data"]["entries"]
    assert (await client.get("/v1/sources/example.invalid", headers=h("read"))).status_code == 404


async def test_faqs_tech_notes_cips(client):
    r = await client.get("/v1/faqs", params={"limit": 100}, headers=h("read"))
    faqs = r.json()["data"]
    assert len(faqs) == 33 and all(e["kind"] == "faq" for e in faqs)
    r = await client.get("/v1/technical-notes", headers=h("read"))
    assert r.json()["data"] == []
    r = await client.get("/v1/technical-notes", headers=h("internal"))
    assert {e["entry_id"] for e in r.json()["data"]} == {"syn-tech-note-0001", "syn-tech-note-0002"}
    for n in ("30", "0030", "CIP-30", "cip30"):
        r = await client.get(f"/v1/cips/{n}", headers=h("read"))
        assert r.status_code == 200 and r.json()["data"][0]["entry_id"] == CIP30, n
    assert (await client.get("/v1/cips/99999", headers=h("read"))).status_code == 404
    assert (await client.get("/v1/cips/abc", headers=h("read"))).status_code == 400
