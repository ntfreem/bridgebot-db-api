import json

import asyncpg
import pytest

from app.core.errors import EmbeddingUnavailable
from app.main import app
from tests.conftest import SAMPLE, SNAP, h

pytestmark = pytest.mark.asyncio
S = SAMPLE["id"]
FULL = SNAP.visible("full")


async def test_discovery(client):
    caps = (await client.get("/v1/capabilities", headers=h("read"))).json()
    assert len(caps["data"]) == 66 and caps["summary"]["capabilities"] == 66
    assert {c["capability_id"] for c in caps["data"]} == {f"KB-{i:03d}" for i in range(1, 67)}
    assert caps["your_data_classes"] == ["org_faq", "public_web"]
    sm = (await client.get("/v1/search-methods", headers=h("read"))).json()
    assert {m["method"] for m in sm["data"]} >= {"hybrid", "bm25", "semantic", "vector", "exact", "phrase", "code"}
    vs = (await client.get("/v1/vector-spaces", headers=h("read"))).json()["data"][0]
    assert vs["dimensions"] == 384 and vs["stored"][0]["dims"] == 384 and vs["stored"][0]["embed_model"] == "BAAI/bge-small-en-v1.5"
    cats = (await client.get("/v1/categories", headers=h("read"))).json()["data"]
    assert sum(c["entries"] for c in cats) == len(SNAP.visible("read"))
    src = (await client.get("/v1/sources", headers=h("read"))).json()["data"]
    assert {s["domain"] for s in src} == {e["domain"] for e in SNAP.visible("read") if e["domain"]}
    sch = (await client.get("/v1/schema", headers=h("read"))).json()
    assert "entry" in sch["data"]["entities"] and "document versions/history" in sch["data"]["not_available"]


async def test_statistics(client):
    s = (await client.get("/v1/stats", headers=h("full"))).json()["data"]["totals"]
    assert s["entries"] == len(FULL) and s["active_entries"] == sum(e["is_active"] for e in FULL)
    assert s["parts"] == sum(e["n_parts"] for e in FULL) and s["embedded_parts"] == sum(e["n_embedded"] for e in FULL)
    s_url = (await client.get("/v1/stats", params={"type": "url"}, headers=h("full"))).json()["data"]["totals"]
    assert s_url["entries"] == sum(e["type"] == "url" for e in FULL)
    q = (await client.get("/v1/quality", headers=h("full"))).json()["data"]
    assert q["embeddings"]["missing"] == sum(e["n_parts"] - e["n_embedded"] for e in FULL)
    assert q["stale_entries"] == sum(e["n_stale"] > 0 for e in FULL) and q["entries_without_parts"] == sum(e["n_parts"] == 0 for e in FULL)
    urls = [e["canonical_url"] for e in FULL if e["canonical_url"]]
    assert len(q["duplicate_canonical_urls"]) == len({u for u in urls if urls.count(u) > 1})
    assert isinstance(q["incomplete_groups"], list) and isinstance(q["near_duplicates"], list)
    f = (await client.get("/v1/freshness", params={"by": "domain"}, headers=h("read"))).json()
    assert f["data"] and f["unavailable"] == ["publication_date", "verification_date"]
    assert (await client.get("/v1/freshness", params={"by": "nope"}, headers=h("read"))).status_code == 422
    cov = (await client.get("/v1/coverage", headers=h("full"))).json()["data"]
    assert cov["field_coverage"]["with_parts"] == sum(e["n_parts"] > 0 for e in FULL)


async def test_export_formats_and_pagination(client):
    pages, cursor = [], None
    while True:
        r = await client.get("/v1/export", params={"limit": 100} | ({"cursor": cursor} if cursor else {}), headers=h("full"))
        assert r.status_code == 200
        pages.append([json.loads(x) for x in r.text.splitlines() if x])
        if not (cursor := r.headers.get("x-next-cursor")):
            break
    assert all(len(p) == 100 for p in pages[:-1]) and len(pages[-1]) <= 100
    exported = [e["entry_id"] for p in pages for e in p]
    assert len(exported) == len(set(exported)) and set(exported) == SNAP.ids("full")
    csv_r = await client.get("/v1/export", params={"format": "csv", "limit": 5}, headers=h("full"))
    assert csv_r.headers["content-type"].startswith("text/csv") and csv_r.text.startswith("entry_id,")
    v1 = await client.get("/v1/export", params={"format": "bridgebot_v1", "entry_id": S}, headers=h("full"))
    rows = v1.json()
    assert rows and all(len(x["content"]) <= 8000 for x in rows)
    if len(rows) > 1:
        assert rows[0]["title"].endswith(f"(part 1/{len(rows)})")
    assert "".join(x["content"] for x in rows) == (await client.get(f"/v1/entries/{S}", headers=h("full"))).json()["data"]["content"]
    assert (await client.get("/v1/export", params={"limit": 501}, headers=h("full"))).status_code == 413
    assert (await client.get("/v1/export", params={"cursor": "zzz"}, headers=h("full"))).status_code == 400


async def test_ops(client):
    r = (await client.get("/v1/ready")).json()
    assert r["status"] == "ready" and all(r["checks"].values())
    v = (await client.get("/v1/version")).json()
    assert v["database"]["pg_search"] == "0.27.0" and v["database"]["pgvector"].startswith("0.8")
    spec = (await client.get("/openapi.json")).json()
    assert spec["openapi"].startswith("3.1")
    ops = [o for p in spec["paths"].values() for o in p.values()]
    assert len({o["operationId"] for o in ops}) == len(ops) and all(o.get("summary") and o.get("description") for o in ops)
    assert {"APIKeyHeader", "HTTPBearer"} <= set(spec["components"]["securitySchemes"])


async def test_request_id_and_body_limit(client):
    r = await client.get("/v1/health", headers={"X-Request-Id": "abc123"})
    assert r.headers["x-request-id"] == "abc123"
    big = {"query": "x", "filters": {"entry_ids": ["a" * 300] * 60}}
    r = await client.post("/v1/search", json=big, headers=h("read"))
    assert r.status_code == 413 and r.json()["type"] == "/errors/limit-exceeded"


async def test_embedding_failure_degrades_or_errors(client, monkeypatch):
    async def boom(text):
        raise EmbeddingUnavailable("The embedding model is not available.")
    monkeypatch.setattr(app.state.embedder, "embed", boom)
    r = await client.post("/v1/search/hybrid", json={"query": "DRep", "limit": 3}, headers=h("read"))
    assert r.status_code == 200 and r.json()["meta"]["degraded"] == ["vector"] and r.json()["data"]
    assert all(x["scores"]["vector_rank"] is None for x in r.json()["data"])
    r = await client.post("/v1/search/hybrid", json={"query": "DRep", "degrade": False}, headers=h("read"))
    assert r.status_code == 503 and r.json()["type"] == "/errors/embedding-unavailable"
    r = await client.post("/v1/search/semantic", json={"query": "DRep"}, headers=h("read"))
    assert r.status_code == 503


async def test_query_timeout_and_db_errors(client, monkeypatch):
    real_read = app.state.db.read
    db = app.state.db

    def failing(exc):
        from contextlib import asynccontextmanager
        from app.core.errors import map_db_error

        @asynccontextmanager
        async def _read(*a, **k):
            raise map_db_error(exc)
            yield  # pragma: no cover
        return _read

    monkeypatch.setattr(db, "read", failing(asyncpg.QueryCanceledError("canceling statement due to statement timeout")))
    r = await client.post("/v1/search/bm25", json={"query": "DRep"}, headers=h("read"))
    assert r.status_code == 504 and r.json()["type"] == "/errors/timeout"
    monkeypatch.setattr(db, "read", failing(ConnectionRefusedError()))
    r = await client.get("/v1/entries", headers=h("read"))
    assert r.status_code == 503 and r.json()["type"] == "/errors/database-unavailable"
    monkeypatch.setattr(db, "read", failing(asyncpg.UndefinedFunctionError("function paradedb.parse does not exist")))
    r = await client.post("/v1/search/bm25", json={"query": "DRep"}, headers=h("read"))
    assert r.status_code == 503 and r.json()["type"] == "/errors/search-unavailable" and "paradedb" not in r.text
    monkeypatch.setattr(db, "read", real_read)


async def test_real_statement_timeout(client, monkeypatch):
    """A genuine statement timeout (1 ms) is reported as 504."""
    monkeypatch.setattr(app.state.db.settings, "statement_timeout_ms", 1)
    r = await client.get("/v1/quality", headers=h("full"))
    assert r.status_code == 504
    monkeypatch.undo()
    assert (await client.get("/v1/quality", headers=h("full"))).status_code == 200


async def test_rate_limit(client):
    from app.core.ratelimit import TokenBucketLimiter
    original = app.state.rate_limiter
    app.state.rate_limiter = TokenBucketLimiter(per_minute=1, burst=2)
    try:
        codes = [(await client.get("/v1/stats", headers=h("read"))).status_code for _ in range(3)]
        assert codes[:2] == [200, 200] and codes[2] == 429
        r = await client.get("/v1/stats", headers=h("read"))
        assert int(r.headers["retry-after"]) >= 1 and r.json()["type"] == "/errors/rate-limited"
    finally:
        app.state.rate_limiter = original
