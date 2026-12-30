#!/usr/bin/env python3
"""Execute the supplied verified SQL query catalogue (42 queries) against the restored fixture, read-only,
and record row counts, timings and the API operation that exposes each query.

Usage: KB_DATABASE_URL=postgresql://... KB_HANDOVER_DIR=/path/to/cardano-kb-api-development-handover \
       python scripts/run_verified_queries.py --out reports/VERIFIED_QUERY_RESULTS.json
"""
import argparse
import asyncio
import json
import os
import time
from pathlib import Path

import asyncpg

FIXTURE_INSTANCE = "11111111-2222-4333-8444-555555555555"

API_MAPPING = {
    "RES-01": "GET /v1/entries/{id}", "RES-02": "GET /v1/entries?title_contains= ; POST /v1/search/exact (field=title)",
    "RES-03": "GET /v1/entries?canonical_url= ; POST /v1/search/exact (field=canonical_url)", "RES-04": "GET /v1/entries/{id}/parts",
    "RES-05": "GET /v1/chunks/{id}", "RES-06": "GET /v1/entries/{id}/reconstruct", "RES-07": "GET /v1/faqs", "RES-08": "GET /v1/technical-notes",
    "RES-09": "GET /v1/categories", "RES-10": "GET /v1/tags", "RES-11": "GET /v1/sources",
    "SRCH-01": "POST /v1/search/bm25", "SRCH-02": "POST /v1/search/bm25 (operator=and)", "SRCH-03": "POST /v1/search/phrase",
    "SRCH-04": "POST /v1/search (method=identifier)", "SRCH-05": "POST /v1/search/exact (match=substring)",
    "SRCH-06": "not exposed: raw Tantivy field/boost syntax is stripped by BridgeBot sanitising (use filters, /v1/search/phrase field=title)",
    "SRCH-07": "POST /v1/search/bm25 (fuzzy=true)", "SRCH-08": "POST /v1/search/bm25 (snippet=true)", "SRCH-09": "POST /v1/search/semantic ; POST /v1/search/vector",
    "SRCH-10": "POST /v1/search/hybrid", "SRCH-11": "GET /v1/chunks/{id}/similar", "SRCH-12": "GET /v1/entries/{id}/related",
    "SRCH-13": "POST /v1/search/code", "STR-01": "GET /v1/entries?type=&category=&min_priority=&is_active=",
    "STR-02": "GET /v1/entries?tag=", "STR-03": "GET /v1/entries?domain=", "STR-04": "GET /v1/entries?created_since=",
    "STR-05": "GET /v1/export (keyset cursor) ; GET /v1/entries (cursor)", "STR-06": "POST /v1/entries/batch", "STR-07": "GET /v1/entries?fields=",
    "STR-08": "POST /v1/search/* filters.group=urls", "ANL-01": "GET /v1/stats", "ANL-02": "GET /v1/coverage", "ANL-03": "GET /v1/quality",
    "ANL-04": "GET /v1/quality", "ANL-05": "GET /v1/quality", "ANL-06": "GET /v1/quality", "ANL-07": "GET /v1/quality",
    "ANL-08": "GET /v1/entries/{id}/provenance", "ANL-09": "GET /v1/freshness", "ANL-10": "GET /v1/quality",
}


def coerce(param: dict, vectors: dict):
    ex, typ = param["example"], param["type"]
    if isinstance(ex, str) and "production workspace id" in ex:
        return FIXTURE_INSTANCE
    if typ.startswith("vector"):
        return vectors["Q_DREP"]
    if isinstance(ex, str) and len(ex) >= 2 and ex[0] == "'" and ex[-1] == "'":
        ex = ex[1:-1]
    if typ == "int":
        return int(ex)
    if typ == "bool":
        return str(ex).lower() == "true"
    if typ == "timestamptz":
        from datetime import datetime
        return datetime.fromisoformat(ex.replace("Z", "+00:00"))
    if typ == "text[]":
        if isinstance(ex, list):
            return ex
        return [t.strip().strip("'") for t in ex.removeprefix("ARRAY[").removesuffix("]").split(",")]
    return ex


async def main(out: str) -> None:
    hand = Path(os.environ["KB_HANDOVER_DIR"])
    reg = json.loads((hand / "queries" / "QUERY_REGISTRY.json").read_text())
    qv = json.loads((hand / "benchmarks" / "query_vectors.json").read_text())["queries"]
    drep = next(v["vector"] for v in qv.values() if v["query"].lower().startswith("what is a drep"))
    vectors = {"Q_DREP": drep}
    conn = await asyncpg.connect(os.environ["KB_DATABASE_URL"])
    await conn.execute("SET paradedb.planner_warnings = off")
    results = []
    for q in reg["queries"]:
        args = [coerce(p, vectors) for p in q["parameters"]]
        t0 = time.perf_counter()
        try:
            async with conn.transaction(readonly=True):
                await conn.execute("SET LOCAL statement_timeout = 5000")
                await conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
                rows = await conn.fetch(q["sql"], *args)
            status, n, err = "passed", len(rows), None
        except Exception as exc:
            status, n, err = "failed", None, f"{type(exc).__name__}: {str(exc)[:200]}"
        results.append({"qid": q["qid"], "name": q["name"], "status": status, "fixture_rows": n, "production_rows": q.get("row_count"),
                        "ms": round((time.perf_counter() - t0) * 1000, 1), "error": err, "api_operation": API_MAPPING.get(q["qid"])})
    await conn.close()
    summary = {"queries": len(results), "passed": sum(r["status"] == "passed" for r in results),
               "failed": sum(r["status"] == "failed" for r in results), "mapped_to_api": sum(1 for r in results if not (r["api_operation"] or "").startswith("not exposed"))}
    Path(out).write_text(json.dumps({"summary": summary, "results": results}, indent=1))
    print(json.dumps(summary))
    for r in results:
        print(f"{r['qid']:8} {r['status']:7} rows={r['fixture_rows']!s:>5} prod={r['production_rows']!s:>5} {r['ms']:>7}ms {r['error'] or ''}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/VERIFIED_QUERY_RESULTS.json")
    asyncio.run(main(ap.parse_args().out))
