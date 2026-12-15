"""Authentication, authorisation and restricted-knowledge isolation across every applicable endpoint."""
import pytest

from tests.conftest import FIX, OTHER, h

pytestmark = pytest.mark.asyncio
TICKET = "syn-ticket-solution-0001"
NOTE = "syn-tech-note-0001"
DOC = "syn-document-0001"
CIP30 = "e4ac9b6a-f804-4023-a907-8adc88294fb1"

PROTECTED_GETS = ["/v1/entries", f"/v1/entries/{CIP30}", f"/v1/entries/{CIP30}/parts", f"/v1/entries/{CIP30}/reconstruct",
                  f"/v1/entries/{CIP30}/provenance", f"/v1/entries/{CIP30}/related", "/v1/chunks", f"/v1/chunks/{CIP30}:1",
                  f"/v1/chunks/{CIP30}:1/provenance", f"/v1/chunks/{CIP30}:1/similar", "/v1/faqs", "/v1/technical-notes", "/v1/cips/30",
                  "/v1/sources", "/v1/sources/cips.cardano.org", "/v1/freshness", "/v1/capabilities", "/v1/categories", "/v1/tags",
                  "/v1/vector-spaces", "/v1/search-methods", "/v1/schema", "/v1/stats", "/v1/coverage", "/v1/quality", "/v1/export", "/metrics"]
PROTECTED_POSTS = [("/v1/entries/batch", {"ids": [CIP30]}), ("/v1/chunks/batch", {"ids": [f"{CIP30}:1"]}), ("/v1/search", {"query": "drep"}),
                   ("/v1/search/exact", {"query": "drep"}), ("/v1/search/phrase", {"query": "drep"}), ("/v1/search/bm25", {"query": "drep"}),
                   ("/v1/search/semantic", {"query": "drep"}), ("/v1/search/vector", {"vector": [0.1] * 384}),
                   ("/v1/search/hybrid", {"query": "drep"}), ("/v1/search/code", {"query": "drep"}), ("/v1/search/batch", {"searches": [{"query": "a"}]})]


async def test_every_endpoint_requires_a_key(client):
    for path in PROTECTED_GETS:
        r = await client.get(path)
        assert r.status_code == 401, path
        assert r.json()["type"] == "/errors/unauthenticated"
    for path, body in PROTECTED_POSTS:
        assert (await client.post(path, json=body)).status_code == 401, path


async def test_invalid_expired_and_bearer_keys(client, keys):
    assert (await client.get("/v1/entries", headers={"X-API-Key": "ckb_tread_wrong"})).status_code == 401
    assert (await client.get("/v1/entries", headers={"X-API-Key": "garbage"})).status_code == 401
    assert (await client.get("/v1/entries", headers={"X-API-Key": keys["read"] + "x"})).status_code == 401
    assert (await client.get("/v1/entries", headers=h("expired"))).status_code == 401
    assert (await client.get("/v1/entries", headers={"Authorization": f"Bearer {keys['read']}"})).status_code == 200


async def test_public_operational_routes(client):
    for path in ("/v1/health", "/v1/ready", "/v1/version", "/openapi.json", "/docs", "/redoc"):
        assert (await client.get(path)).status_code == 200, path


async def test_scope_requirements(client):
    for path in ("/v1/entries", "/v1/stats", "/v1/capabilities"):
        r = await client.get(path, headers=h("noread"))
        assert r.status_code == 403 and r.json()["type"] == "/errors/forbidden", path
    assert (await client.get("/v1/export", headers=h("read"))).status_code == 403
    assert (await client.get("/metrics", headers=h("read"))).status_code == 403
    m = await client.get("/metrics", headers=h("full"))
    assert m.status_code == 200 and "kb_api_requests_total" in m.text and "kb_api_dependency_database_up" in m.text


async def test_restricted_records_hidden_by_direct_access(client):
    for rid in (TICKET, NOTE, DOC):
        assert (await client.get(f"/v1/entries/{rid}", headers=h("read"))).status_code == 404
        assert (await client.get(f"/v1/chunks/{rid}:1", headers=h("read"))).status_code == 404
        assert (await client.get(f"/v1/entries/{rid}/reconstruct", headers=h("read"))).status_code == 404
        assert (await client.get(f"/v1/entries/{rid}/provenance", headers=h("read"))).status_code == 404
    assert (await client.get(f"/v1/entries/{TICKET}", headers=h("internal"))).status_code == 404
    assert (await client.get(f"/v1/entries/{NOTE}", headers=h("internal"))).status_code == 200
    r = await client.get(f"/v1/entries/{TICKET}", headers=h("full"))
    assert r.status_code == 200 and r.json()["data"]["data_class"] == "customer_ticket_solution"


async def test_client_filters_cannot_widen_access(client):
    r = await client.get("/v1/entries", params={"kind": "ticket_solution", "data_class": "customer_ticket_solution"}, headers=h("read"))
    assert r.json()["data"] == []
    r = await client.post("/v1/search/bm25", json={"query": "redeem portal address", "limit": 50,
                                                   "filters": {"entry_ids": [TICKET], "data_classes": ["customer_ticket_solution"]}}, headers=h("read"))
    assert r.json()["data"] == []
    r = await client.get("/v1/entries", params={"tag": "zendesk"}, headers=h("internal"))
    assert r.json()["data"] == []


async def test_restricted_never_in_search_results(client):
    queries = [("redeem portal rejects address", "bm25"), ("transaction fails after signing", "hybrid"), ("thaw schedule Discord", "semantic"),
               ("wallet shows an outdated balance", "hybrid"), ("node operations checklist", "bm25"), ("SYNTHETIC EXAMPLE", "exact")]
    for q, m in queries:
        r = await client.post("/v1/search", json={"query": q, "method": m, "limit": 50, "min_similarity": -1}, headers=h("read"))
        assert r.status_code == 200
        assert not [x for x in r.json()["data"] if x["entry_id"].startswith("syn-")], (q, m)
        full = await client.post("/v1/search", json={"query": q, "method": m, "limit": 50, "min_similarity": -1}, headers=h("full"))
        assert any(x["entry_id"].startswith("syn-") for x in full.json()["data"]), (q, m)


async def test_inactive_never_in_search(client):
    r = await client.post("/v1/search/bm25", json={"query": "inactive entries stored", "limit": 50}, headers=h("full"))
    assert "syn-tech-note-0002" not in {x["entry_id"] for x in r.json()["data"]}


async def test_restricted_not_in_similarity(client):
    for path in (f"/v1/chunks/{CIP30}:1/similar?limit=50", f"/v1/entries/{CIP30}/related?limit=50"):
        r = await client.get(path, headers=h("read"))
        assert not [x for x in r.json()["data"] if x["entry_id"].startswith("syn-")]
    c = (await client.get(f"/v1/chunks/{TICKET}:1", params={"include_embedding": "true"}, headers=h("full"))).json()["data"]
    r = await client.post("/v1/search/vector", json={"vector": c["embedding"], "limit": 50, "min_similarity": -1}, headers=h("read"))
    assert not [x for x in r.json()["data"] if x["entry_id"].startswith("syn-")]


async def test_restricted_not_in_counts_or_metadata(client):
    s_read = (await client.get("/v1/stats", headers=h("read"))).json()["data"]
    s_full = (await client.get("/v1/stats", headers=h("full"))).json()["data"]
    assert s_full["totals"]["entries"] == 207 and s_read["totals"]["entries"] == 201
    assert {k["data_class"] for k in s_read["by_kind"]} <= {"public_web", "org_faq"}
    tags = {t["tag"] for t in (await client.get("/v1/tags", params={"limit": 1000}, headers=h("read"))).json()["data"]}
    assert not {t for t in tags if t.startswith("zendesk") or t == "synthetic-fixture"}
    full_tags = {t["tag"] for t in (await client.get("/v1/tags", params={"limit": 1000}, headers=h("full"))).json()["data"]}
    assert "zendesk" in full_tags
    q = (await client.get("/v1/quality", headers=h("read"))).json()["data"]
    assert q["embeddings"]["total"] == s_read["totals"]["parts"]
    cov = (await client.get("/v1/coverage", headers=h("read"))).json()["data"]
    assert cov["field_coverage"]["entries"] == 201


async def test_restricted_not_in_export(client):
    r = await client.get("/v1/export", params={"limit": 500}, headers=h("exportonly"))
    lines = [x for x in r.text.splitlines() if x]
    assert r.status_code == 200 and len(lines) == 201 and "syn-ticket" not in r.text and "syn-tech-note" not in r.text
    r = await client.get("/v1/export", params={"limit": 500}, headers=h("full"))
    assert len([x for x in r.text.splitlines() if x]) == 207


async def test_workspace_isolation(client):
    assert (await client.get(f"/v1/entries/{CIP30}", headers=h("other"))).status_code == 404
    r = await client.get("/v1/stats", headers=h("other"))
    assert r.json()["data"]["totals"]["entries"] == 0
    r = await client.post("/v1/search", json={"query": "DRep"}, headers=h("other"))
    assert r.json()["data"] == []
    r = await client.get("/v1/entries", params={"instance_id": FIX}, headers=h("other"))
    assert r.status_code == 403
    r = await client.get("/v1/entries", params={"instance_id": OTHER}, headers=h("read"))
    assert r.status_code == 403
    r = await client.get("/v1/entries", params={"instance_id": FIX, "limit": 1}, headers=h("read"))
    assert r.status_code == 200


async def test_errors_do_not_leak_internals(client):
    r = await client.get("/v1/entries", params={"created_since": "not-a-date"}, headers=h("read"))
    assert r.status_code == 422
    text = r.text.lower()
    assert "select" not in text and "postgresql://" not in text and "traceback" not in text
