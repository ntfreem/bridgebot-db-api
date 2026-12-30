"""Authentication, authorisation and restricted-knowledge isolation across every applicable endpoint (against the live snapshot)."""
import re

import pytest

from tests.conftest import DOC, FIX, NOTE, OTHER, SAMPLE, SNAP, TICKET, h

pytestmark = pytest.mark.asyncio
S = SAMPLE["id"]
HIDDEN_FROM_READ = SNAP.hidden_from("read")
HIDDEN_FROM_INTERNAL = SNAP.hidden_from("internal")
RESTRICTED = [e for e in SNAP.of_class("customer_ticket_solution") if e["n_parts"]]
needs_restricted = pytest.mark.skipif(not RESTRICTED, reason="workspace has no restricted (customer ticket) entries")

PROTECTED_GETS = ["/v1/entries", f"/v1/entries/{S}", f"/v1/entries/{S}/parts", f"/v1/entries/{S}/reconstruct",
                  f"/v1/entries/{S}/provenance", f"/v1/entries/{S}/related", "/v1/chunks", f"/v1/chunks/{S}:1",
                  f"/v1/chunks/{S}:1/provenance", f"/v1/chunks/{S}:1/similar", "/v1/faqs", "/v1/technical-notes", "/v1/cips/1",
                  "/v1/sources", f"/v1/sources/{SAMPLE['domain']}", "/v1/freshness", "/v1/capabilities", "/v1/categories", "/v1/tags",
                  "/v1/vector-spaces", "/v1/search-methods", "/v1/schema", "/v1/stats", "/v1/coverage", "/v1/quality", "/v1/export", "/metrics"]
PROTECTED_POSTS = [("/v1/entries/batch", {"ids": [S]}), ("/v1/chunks/batch", {"ids": [f"{S}:1"]}), ("/v1/search", {"query": "drep"}),
                   ("/v1/search/exact", {"query": "drep"}), ("/v1/search/phrase", {"query": "drep"}), ("/v1/search/bm25", {"query": "drep"}),
                   ("/v1/search/semantic", {"query": "drep"}), ("/v1/search/vector", {"vector": [0.1] * 384}),
                   ("/v1/search/hybrid", {"query": "drep"}), ("/v1/search/code", {"query": "drep"}), ("/v1/search/batch", {"searches": [{"query": "a"}]})]


def leaked(r, hidden: set) -> list:
    return [x["entry_id"] for x in r.json()["data"] if x["entry_id"] in hidden or x.get("data_class") == "customer_ticket_solution"]


def query_from(entry: dict) -> str:
    """A searchable query built from an entry's own title (punctuation stripped, at most 8 words)."""
    words = re.findall(r"[A-Za-z0-9]{3,}", entry["title"])
    return " ".join(words[:8]) or entry["title"]


async def test_every_endpoint_requires_a_key(client):
    for path in PROTECTED_GETS:
        r = await client.get(path)
        assert r.status_code == 401, path
        assert r.json()["type"] == "/errors/unauthenticated"
    for path, body in PROTECTED_POSTS:
        assert (await client.post(path, json=body)).status_code == 401, path


async def test_invalid_expired_and_bearer_keys(client, keys):
    assert (await client.get("/v1/entries", headers={"X-API-Key": "bbkb_tread_wrong"})).status_code == 401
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
    probes = [e for e in (TICKET, NOTE, DOC) if e]
    if not probes:
        pytest.skip("workspace has no restricted or internal entries")
    for e in probes:
        rid = e["id"]
        assert (await client.get(f"/v1/entries/{rid}", headers=h("read"))).status_code == 404, rid
        assert (await client.get(f"/v1/chunks/{rid}:1", headers=h("read"))).status_code == 404, rid
        assert (await client.get(f"/v1/entries/{rid}/reconstruct", headers=h("read"))).status_code == 404, rid
        assert (await client.get(f"/v1/entries/{rid}/provenance", headers=h("read"))).status_code == 404, rid
    if TICKET:
        assert (await client.get(f"/v1/entries/{TICKET['id']}", headers=h("internal"))).status_code == 404
        r = await client.get(f"/v1/entries/{TICKET['id']}", headers=h("full"))
        assert r.status_code == 200 and r.json()["data"]["data_class"] == "customer_ticket_solution"
    if NOTE:
        assert (await client.get(f"/v1/entries/{NOTE['id']}", headers=h("internal"))).status_code == 200


async def test_every_restricted_entry_is_hidden(client):
    """Direct lookup of *every* entry the read key must not see returns 404 (batch endpoint, 100 ids per call)."""
    hidden = sorted(HIDDEN_FROM_READ)
    if not hidden:
        pytest.skip("nothing is hidden from kb.read in this workspace")
    for i in range(0, len(hidden), 100):
        chunk = hidden[i:i + 100]
        r = await client.post("/v1/entries/batch", json={"ids": chunk}, headers=h("read"))
        assert r.status_code == 200 and r.json()["data"] == [] and sorted(r.json()["missing"]) == chunk


@needs_restricted
async def test_client_filters_cannot_widen_access(client):
    r = await client.get("/v1/entries", params={"kind": "ticket_solution", "data_class": "customer_ticket_solution"}, headers=h("read"))
    assert r.json()["data"] == []
    t = RESTRICTED[0]
    r = await client.post("/v1/search/bm25", json={"query": query_from(t), "limit": 50,
                                                   "filters": {"entry_ids": [t["id"]], "data_classes": ["customer_ticket_solution"]}}, headers=h("read"))
    assert r.json()["data"] == []
    r = await client.get("/v1/entries", params={"tag": "zendesk"}, headers=h("internal"))
    assert r.json()["data"] == []


@needs_restricted
async def test_restricted_never_in_search_results(client):
    """Queries built from restricted entries' own titles: never returned to kb.read / kb.internal, found by the full key."""
    sample = RESTRICTED[:: max(1, len(RESTRICTED) // 4)][:4]
    found_by_full = 0
    for t in sample:
        q = query_from(t)
        for m in ("bm25", "hybrid", "semantic"):
            body = {"query": q, "method": m, "limit": 50, "min_similarity": -1}
            for key, hidden in (("read", HIDDEN_FROM_READ), ("internal", HIDDEN_FROM_INTERNAL)):
                r = await client.post("/v1/search", json=body, headers=h(key))
                assert r.status_code == 200
                assert not leaked(r, hidden), (key, q, m, leaked(r, hidden)[:5])
            full = await client.post("/v1/search", json=body, headers=h("full"))
            found_by_full += any(x["data_class"] == "customer_ticket_solution" for x in full.json()["data"])
        exact = await client.post("/v1/search/exact", json={"query": t["title"], "match": "equals", "field": "title"}, headers=h("read"))
        assert exact.json()["data"] == [], t["id"]
    assert found_by_full, "the full key found no restricted entries: the leak checks above would be vacuous"


async def test_inactive_never_in_search(client):
    inactive = [e for e in SNAP.visible("full") if not e["is_active"] and e["n_parts"]]
    if not inactive:
        pytest.skip("workspace has no inactive entries")
    for e in inactive[:5]:
        r = await client.post("/v1/search/bm25", json={"query": query_from(e), "limit": 50}, headers=h("full"))
        assert e["id"] not in {x["entry_id"] for x in r.json()["data"]}


async def test_restricted_not_in_similarity(client):
    for path in (f"/v1/chunks/{S}:1/similar?limit=50", f"/v1/entries/{S}/related?limit=50"):
        r = await client.get(path, headers=h("read"))
        assert not leaked(r, HIDDEN_FROM_READ), path
    if RESTRICTED:
        t = RESTRICTED[0]["id"]
        c = (await client.get(f"/v1/chunks/{t}:1", params={"include_embedding": "true"}, headers=h("full"))).json()["data"]
        for key, hidden in (("read", HIDDEN_FROM_READ), ("internal", HIDDEN_FROM_INTERNAL)):
            r = await client.post("/v1/search/vector", json={"vector": c["embedding"], "limit": 50, "min_similarity": -1}, headers=h(key))
            assert not leaked(r, hidden), key


async def test_restricted_not_in_counts_or_metadata(client):
    s_read = (await client.get("/v1/stats", headers=h("read"))).json()["data"]
    s_full = (await client.get("/v1/stats", headers=h("full"))).json()["data"]
    assert s_full["totals"]["entries"] == len(SNAP.visible("full")) and s_read["totals"]["entries"] == len(SNAP.visible("read"))
    assert {k["data_class"] for k in s_read["by_kind"]} <= {"public_web", "org_faq"}
    tags = {t["tag"] for t in (await client.get("/v1/tags", params={"limit": 1000}, headers=h("read"))).json()["data"]}
    assert not {t for t in tags if t.startswith("zendesk")}
    full_tags = {t["tag"] for t in (await client.get("/v1/tags", params={"limit": 1000}, headers=h("full"))).json()["data"]}
    assert full_tags == {t for e in SNAP.visible("full") for t in e["tags"]} or len(full_tags) == 1000
    q = (await client.get("/v1/quality", headers=h("read"))).json()["data"]
    assert q["embeddings"]["total"] == s_read["totals"]["parts"] == sum(e["n_parts"] for e in SNAP.visible("read"))
    cov = (await client.get("/v1/coverage", headers=h("read"))).json()["data"]
    assert cov["field_coverage"]["entries"] == len(SNAP.visible("read"))
    cats = (await client.get("/v1/categories", headers=h("read"))).json()["data"]
    assert sum(c["entries"] for c in cats) == len(SNAP.visible("read"))


async def test_restricted_not_in_export(client):
    async def export_all(key):
        lines, cursor = [], None
        while True:
            r = await client.get("/v1/export", params={"limit": 500} | ({"cursor": cursor} if cursor else {}), headers=h(key))
            assert r.status_code == 200
            lines += [x for x in r.text.splitlines() if x]
            if not (cursor := r.headers.get("x-next-cursor")):
                return "\n".join(lines), len(lines)
    text, n = await export_all("exportonly")
    assert n == len(SNAP.visible("read"))
    assert not [i for i in HIDDEN_FROM_READ if i in text]
    _, n_full = await export_all("full")
    assert n_full == len(SNAP.visible("full"))


async def test_workspace_isolation(client):
    assert (await client.get(f"/v1/entries/{S}", headers=h("other"))).status_code == 404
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


async def test_search_body_workspace_filter(client):
    """A key granted several workspaces can search just one of them; it cannot name a workspace it was not granted."""
    q = {"query": query_from(SAMPLE)}
    mixed = (await client.post("/v1/search", json=q, headers=h("both"))).json()["data"]
    assert mixed and {x["instance_id"] for x in mixed} == {FIX}
    r = await client.post("/v1/search", json={**q, "instance_id": FIX}, headers=h("both"))
    assert r.status_code == 200 and {x["instance_id"] for x in r.json()["data"]} == {FIX}
    r = await client.post("/v1/search", json={**q, "instance_id": OTHER}, headers=h("both"))
    assert r.status_code == 200 and r.json()["data"] == []
    r = await client.post("/v1/search/vector", json={"vector": [0.1] * 384, "instance_id": OTHER}, headers=h("both"))
    assert r.status_code == 200 and r.json()["data"] == []
    # Not granted: refused, never silently widened or emptied.
    r = await client.post("/v1/search", json={**q, "instance_id": OTHER}, headers=h("read"))
    assert r.status_code == 403
    r = await client.post("/v1/search/hybrid", json={**q, "instance_id": OTHER}, headers=h("read"))
    assert r.status_code == 403
    # The body cannot widen a request the query parameter already narrowed.
    r = await client.post("/v1/search", params={"instance_id": FIX}, json={**q, "instance_id": OTHER}, headers=h("both"))
    assert r.status_code == 403
    # Batch: each search may name its own workspace.
    r = await client.post("/v1/search/batch", json={"searches": [{**q, "instance_id": FIX}, {**q, "instance_id": OTHER}]}, headers=h("both"))
    items = r.json()["data"]
    assert items[0]["ok"] and items[0]["result"]["data"]
    assert items[1]["ok"] and items[1]["result"]["data"] == []


async def test_key_file_reloads_without_restart(client):
    """Keys added to or revoked in the key file apply on the next request; a broken file keeps the previous keys."""
    import hashlib
    import json
    import os
    import secrets

    path = os.environ["KB_API_KEYS_FILE"]
    original = open(path).read()
    raw = f"bbkb_treload_{secrets.token_urlsafe(24)}"
    rec = {"key_id": "treload", "key_sha256": hashlib.sha256(raw.encode()).hexdigest(), "scopes": ["kb.read"], "instance_ids": [FIX]}

    def write(text):
        with open(path + ".tmp", "w") as fh:
            fh.write(text)
        os.replace(path + ".tmp", path)

    try:
        assert (await client.get("/v1/stats", headers={"X-API-Key": raw})).status_code == 401
        write(json.dumps(json.loads(original) + [rec]))
        assert (await client.get("/v1/stats", headers={"X-API-Key": raw})).status_code == 200
        write("{not json")
        assert (await client.get("/v1/stats", headers={"X-API-Key": raw})).status_code == 200
        assert (await client.get("/v1/stats", headers=h("read"))).status_code == 200
        write(original)
        assert (await client.get("/v1/stats", headers={"X-API-Key": raw})).status_code == 401
    finally:
        write(original)


async def test_errors_do_not_leak_internals(client):
    r = await client.get("/v1/entries", params={"created_since": "not-a-date"}, headers=h("read"))
    assert r.status_code == 422
    text = r.text.lower()
    assert "select" not in text and "postgresql://" not in text and "traceback" not in text


async def test_key_prefixes():
    # New keys are bbkb_<key_id>_<secret>; keys issued before the rename (ckb_...) keep working.
    from app.security.auth import parse_key_id
    assert parse_key_id("bbkb_local1_secret") == "local1"
    assert parse_key_id("ckb_local1_secret") == "local1"
    assert parse_key_id("xkb_local1_secret") is None
    assert parse_key_id("bbkb__secret") is None


async def test_workspace_keys_from_table(client):
    """Spec 063: keys BridgeBot writes to kb_api_keys work at once, see only their workspace, and stop when disabled,
    expired or removed. Needs KB_TEST_ADMIN_DATABASE_URL (a login that can write kb_api_keys) and the table."""
    import hashlib
    import os
    import secrets
    from datetime import datetime, timezone

    import asyncpg

    dsn = os.environ.get("KB_TEST_ADMIN_DATABASE_URL")
    if not dsn:
        pytest.skip("KB_TEST_ADMIN_DATABASE_URL not set")
    conn = await asyncpg.connect(dsn)
    try:
        if not await conn.fetchval("SELECT to_regclass('public.kb_api_keys') IS NOT NULL"):
            pytest.skip("kb_api_keys table not present (BridgeBot creates it)")
        raw = {n: f"bbkb_t063{n}_{secrets.token_urlsafe(24)}" for n in ("good", "off", "old", "gone")}
        rows = {"good": (False, None), "off": (True, None), "old": (False, datetime(2020, 1, 1, tzinfo=timezone.utc)), "gone": (False, None)}
        for n, (disabled, exp) in rows.items():
            await conn.execute(
                "INSERT INTO kb_api_keys (key_id, key_sha256, instance_ids, scopes, name, disabled, expires_at) "
                "VALUES ($1, $2, $3, $4, 'test', $5, $6)",
                f"t063{n}", hashlib.sha256(raw[n].encode()).hexdigest(), [FIX], ["kb.read", "kb.internal"], disabled, exp)
        key = lambda n: {"X-API-Key": raw[n]}  # noqa: E731
        r = await client.get("/v1/stats", headers=key("good"))
        same_scopes_file_key = await client.get("/v1/stats", headers=h("internal"))
        assert r.status_code == 200 and r.json()["data"]["totals"] == same_scopes_file_key.json()["data"]["totals"]
        assert (await client.get("/v1/entries", params={"instance_id": OTHER}, headers=key("good"))).status_code == 403
        assert (await client.post("/v1/search", json={"query": "a", "instance_id": OTHER}, headers=key("good"))).status_code == 403
        assert (await client.get("/v1/stats", headers=key("off"))).status_code == 401
        assert (await client.get("/v1/stats", headers=key("old"))).status_code == 401
        assert (await client.get("/v1/stats", headers=key("gone"))).status_code == 200
        await conn.execute("DELETE FROM kb_api_keys WHERE key_id = 't063gone'")
        assert (await client.get("/v1/stats", headers=key("gone"))).status_code == 401
        # A wrong secret for a known key id is still refused.
        assert (await client.get("/v1/stats", headers={"X-API-Key": "bbkb_t063good_wrong"})).status_code == 401
    finally:
        await conn.execute("DELETE FROM kb_api_keys WHERE key_id LIKE 't063%'")
        await conn.close()
