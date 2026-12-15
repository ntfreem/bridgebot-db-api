import re

import pytest

from tests.conftest import INACTIVE, NOTE, SAMPLE, SNAP, TICKET, collect, h

pytestmark = pytest.mark.asyncio

S = SAMPLE["id"]


async def test_list_entries_default_fields_and_pagination(client):
    r = await client.get("/v1/entries", params={"limit": 5}, headers=h("full"))
    assert r.status_code == 200
    body = r.json()
    assert len(body["data"]) == min(5, len(SNAP.visible("full")))
    assert body["page"]["next_cursor"] or len(SNAP.visible("full")) <= 5
    first = body["data"][0]
    assert first["content"] is None and first["metadata"] is not None and first["provenance"] is not None
    if body["page"]["next_cursor"]:
        seen = {e["entry_id"] for e in body["data"]}
        r = await client.get("/v1/entries", params={"limit": 5, "cursor": body["page"]["next_cursor"]}, headers=h("full"))
        assert r.status_code == 200 and not seen & {e["entry_id"] for e in r.json()["data"]}


async def test_entries_full_scan_is_complete_and_deterministic(client):
    ids = [e["entry_id"] for e in await collect(client, "/v1/entries", "full", {"sort": "id", "order": "asc"})]
    assert len(ids) == len(set(ids)) and ids == sorted(ids)
    assert set(ids) == SNAP.ids("full")


async def test_cursor_bound_to_filters(client):
    r = await client.get("/v1/entries", params={"limit": 2}, headers=h("full"))
    cur = r.json()["page"]["next_cursor"]
    assert cur
    bad = await client.get("/v1/entries", params={"limit": 2, "cursor": cur, "type": "faq"}, headers=h("full"))
    assert bad.status_code == 400 and bad.json()["type"] == "/errors/invalid-request"
    junk = await client.get("/v1/entries", params={"cursor": "!!!"}, headers=h("full"))
    assert junk.status_code == 400


async def test_entry_filters(client):
    dom = SAMPLE["domain"]
    data = await collect(client, "/v1/entries", "read", {"type": "url", "domain": dom})
    want = {e["id"] for e in SNAP.visible("read") if e["type"] == "url" and e["domain"] == dom}
    assert data and {e["entry_id"] for e in data} == want
    assert all(e["type"] == "url" and e["provenance"]["domain"] == dom for e in data)

    data = await collect(client, "/v1/entries", "read", {"min_priority": 2})
    assert {e["entry_id"] for e in data} == {e["id"] for e in SNAP.visible("read") if e["priority"] >= 2}
    assert all(e["metadata"]["priority"] >= 2 for e in data)

    data = await collect(client, "/v1/entries", "full", {"is_active": "false"})
    assert {e["entry_id"] for e in data} == {e["id"] for e in SNAP.visible("full") if not e["is_active"]}

    data = await collect(client, "/v1/entries", "full", {"tag": "zendesk"})
    assert {e["entry_id"] for e in data} == {e["id"] for e in SNAP.visible("full") if "zendesk" in e["tags"]}

    data = await collect(client, "/v1/entries", "read", {"title_contains": SAMPLE["title"].lower()})
    assert S in {e["entry_id"] for e in data}
    assert all(SAMPLE["title"].lower() in e["title"].lower() for e in data)

    data = await collect(client, "/v1/entries", "read", {"canonical_url": SAMPLE["canonical_url"]})
    assert [e["entry_id"] for e in data] == [S]

    dated = sorted((e["created_at"] for e in SNAP.visible("full") if e["created_at"]), reverse=True)
    if dated:
        since = dated[min(9, len(dated) - 1)]
        data = await collect(client, "/v1/entries", "full", {"created_since": since, "sort": "created_at"})
        assert len(data) >= 1 and all(e["provenance"]["ingested_at"] is not None for e in data)

    data = await collect(client, "/v1/entries", "full", {"kind": "ticket_solution"})
    assert {e["entry_id"] for e in data} == {e["id"] for e in SNAP.visible("full") if e["kind"] == "ticket_solution"}


async def test_sorting_validation(client):
    assert (await client.get("/v1/entries", params={"sort": "content"}, headers=h("read"))).status_code == 422
    assert (await client.get("/v1/entries", params={"type": "bogus"}, headers=h("read"))).status_code == 400
    assert (await client.get("/v1/entries", params={"instance_id": ""}, headers=h("read"))).status_code == 200
    assert (await client.get("/v1/entries", params={"order": "sideways"}, headers=h("read"))).status_code == 422
    assert (await client.get("/v1/entries", params={"limit": 101}, headers=h("read"))).status_code == 413
    assert (await client.get("/v1/entries", params={"fields": "secret"}, headers=h("read"))).status_code == 400
    r = await client.get("/v1/entries", params={"sort": "id", "order": "asc", "limit": 100}, headers=h("read"))
    ids = [e["entry_id"] for e in r.json()["data"]]
    assert ids == sorted(ids)


async def test_get_entry_and_field_selection(client):
    r = await client.get(f"/v1/entries/{S}", headers=h("read"))
    assert r.status_code == 200
    e = r.json()["data"]
    assert e["title"] == SAMPLE["title"] and e["kind"] == "url" and e["data_class"] == "public_web"
    assert len(e["content"]) == e["metadata"]["content_chars"] == SAMPLE["chars"] and e["metadata"]["parts"] == SAMPLE["n_parts"]
    assert e["provenance"]["url"] == SAMPLE["url"] and e["provenance"]["fingerprint_current"] is True
    assert "publication_date" in e["provenance"]["unavailable"]
    r = await client.get(f"/v1/entries/{S}", params={"fields": "identifiers"}, headers=h("read"))
    e = r.json()["data"]
    assert e["content"] is None and e["metadata"] is None and e["provenance"] is None and e["fields_included"] == ["identifiers"]


async def test_missing_entry(client):
    r = await client.get("/v1/entries/does-not-exist", headers=h("read"))
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["type"] == "/errors/not-found" and r.json()["request_id"]


async def test_batch_entries_partial(client):
    hidden = [TICKET["id"]] if TICKET else []
    r = await client.post("/v1/entries/batch", json={"ids": [S, "nope", *hidden]}, headers=h("read"))
    assert r.status_code == 200
    assert [e["entry_id"] for e in r.json()["data"]] == [S]
    assert r.json()["missing"] == ["nope", *hidden]
    assert (await client.post("/v1/entries/batch", json={"ids": []}, headers=h("read"))).status_code == 422
    assert (await client.post("/v1/entries/batch", json={"ids": [str(i) for i in range(101)]}, headers=h("read"))).status_code == 422


async def test_parts_and_reconstruction(client):
    n = SAMPLE["n_parts"]
    r = await client.get(f"/v1/entries/{S}/parts", headers=h("read"))
    parts = r.json()["data"]
    assert [p["part"] for p in parts] == list(range(1, n + 1)) and all(p["parts"] == n for p in parts)
    assert parts[0]["provenance"] is None and parts[0]["content"]
    r = await client.get(f"/v1/entries/{S}/reconstruct", headers=h("read"))
    d = r.json()["data"]
    assert d["complete"] is True and d["missing_parts"] == [] and d["all_parts_are_verbatim_slices"] is True
    assert d["reconstructed_from_parts_matches"] is True and d["content_chars"] == SAMPLE["chars"] and d["issues"] == []


async def test_reconstruct_every_entry(client):
    """Every entry whose parts are complete and current must reconstruct exactly (others are reported, not failed)."""
    ids = [e["entry_id"] for e in await collect(client, "/v1/entries", "full", {"fields": "identifiers", "sort": "id"})]
    assert set(ids) == SNAP.ids("full")
    healthy = {e["id"] for e in SNAP.visible("full") if e["n_parts"] > 0 and e["n_stale"] == 0}
    bad = []
    for eid in ids:
        d = (await client.get(f"/v1/entries/{eid}/reconstruct", params={"include_content": "false"}, headers=h("full"))).json()["data"]
        if eid in healthy and not (d["complete"] and d["reconstructed_from_parts_matches"]):
            bad.append((eid, d.get("issues")))
    assert not bad, bad[:10]


async def test_chunks(client):
    r = await client.get(f"/v1/chunks/{S}:1", params={"include_embedding": "true"}, headers=h("read"))
    c = r.json()["data"]
    assert c["entry_id"] == S and c["part"] == 1 and len(c["embedding"]) == 384
    assert c["provenance"]["level"] == "inherited_from_entry" and c["metadata"]["embed_model"] == "BAAI/bge-small-en-v1.5"
    chunks = await collect(client, "/v1/chunks", "read", {"entry_id": S})
    assert len(chunks) == SAMPLE["n_parts"]
    r = await client.post("/v1/chunks/batch", json={"ids": [f"{S}:2", f"{S}:9999"]}, headers=h("read"))
    assert [c["chunk_id"] for c in r.json()["data"]] == [f"{S}:2"] and r.json()["missing"] == [f"{S}:9999"]
    assert (await client.get(f"/v1/chunks/{S}:9999", headers=h("read"))).status_code == 404


async def test_provenance(client):
    r = await client.get(f"/v1/entries/{S}/provenance", headers=h("read"))
    p = r.json()["data"]
    assert p["domain"] == SAMPLE["domain"] and p["content_fingerprint"] and p["citation"]["title"] == SAMPLE["title"]
    r = await client.get(f"/v1/chunks/{S}:3/provenance", headers=h("read"))
    p = r.json()
    assert p["data"]["level"] == "inherited_from_entry" and p["meta"]["part"] == 3 and p["data"]["fingerprint_current"] is True
    r = await client.get(f"/v1/sources/{SAMPLE['domain']}", headers=h("read"))
    assert r.status_code == 200 and r.json()["data"]["entries"]
    assert (await client.get("/v1/sources/example.invalid", headers=h("read"))).status_code == 404


async def test_faqs_and_tech_notes(client):
    faqs = await collect(client, "/v1/faqs", "read")
    assert {e["entry_id"] for e in faqs} == {e["id"] for e in SNAP.visible("read") if e["type"] == "faq"}
    assert all(e["kind"] == "faq" for e in faqs)
    r = await client.get("/v1/technical-notes", headers=h("read"))
    assert r.json()["data"] == []
    notes = await collect(client, "/v1/technical-notes", "internal")
    assert {e["entry_id"] for e in notes} == {e["id"] for e in SNAP.of_class("internal_tech_note")}


async def test_cips(client):
    m = re.match(r"CIP-0*(\d+)", SAMPLE["title"], re.I)
    if not m:
        pytest.skip("sample entry is not a CIP")
    n = m.group(1)
    for variant in (n, n.zfill(4), f"CIP-{n}", f"cip{n}"):
        r = await client.get(f"/v1/cips/{variant}", headers=h("read"))
        assert r.status_code == 200 and S in {e["entry_id"] for e in r.json()["data"]}, variant
    assert (await client.get("/v1/cips/99999", headers=h("read"))).status_code == 404
    assert (await client.get("/v1/cips/abc", headers=h("read"))).status_code == 400


async def test_inactive_entry_listed_but_flagged(client):
    if not INACTIVE:
        pytest.skip("workspace has no inactive entries")
    r = await client.get(f"/v1/entries/{INACTIVE['id']}", headers=h("full"))
    assert r.status_code == 200 and r.json()["data"]["metadata"]["is_active"] is False


async def test_tech_note_visible_to_internal_only(client):
    if not NOTE:
        pytest.skip("workspace has no technical notes")
    assert (await client.get(f"/v1/entries/{NOTE['id']}", headers=h("read"))).status_code == 404
    r = await client.get(f"/v1/entries/{NOTE['id']}", headers=h("internal"))
    assert r.status_code == 200 and r.json()["data"]["data_class"] == "internal_tech_note"
