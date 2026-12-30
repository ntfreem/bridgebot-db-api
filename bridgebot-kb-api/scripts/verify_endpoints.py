#!/usr/bin/env python3
"""Call every route of a running bridgebot-kb-api over HTTP and record status, latency and basic contract checks.

Usage: KB_API_URL=http://localhost:8080 KB_API_KEY=<full-scope key> KB_API_KEY_READ=<kb.read-only key> \
       python scripts/verify_endpoints.py --out reports/ENDPOINT_VERIFICATION_RESULTS.json
"""
import argparse
import asyncio
import json
import os
import time
from pathlib import Path

import httpx

E = "e4ac9b6a-f804-4023-a907-8adc88294fb1"
C = f"{E}:1"
VEC_HOLDER = {}

CALLS = [
    ("GET", "/v1/entries", {"limit": 5}, None), ("GET", f"/v1/entries/{E}", None, None), ("POST", "/v1/entries/batch", None, {"ids": [E, "missing-id"]}),
    ("GET", f"/v1/entries/{E}/parts", None, None), ("GET", f"/v1/entries/{E}/reconstruct", {"include_content": "false"}, None),
    ("GET", "/v1/chunks", {"entry_id": E, "limit": 5}, None), ("GET", f"/v1/chunks/{C}", None, None), ("POST", "/v1/chunks/batch", None, {"ids": [C]}),
    ("GET", "/v1/faqs", None, None), ("GET", "/v1/technical-notes", None, None),
    ("POST", "/v1/search", None, {"query": "What is a DRep?"}), ("POST", "/v1/search/exact", None, {"query": "cardano-cli", "limit": 3}),
    ("POST", "/v1/search/phrase", None, {"query": "plutus v3"}), ("POST", "/v1/search/bm25", None, {"query": "DRep vote delegation"}),
    ("POST", "/v1/search/semantic", None, {"query": "How are stake pool rewards calculated?"}), ("POST", "/v1/search/vector", None, "VECTOR"),
    ("POST", "/v1/search/hybrid", None, {"query": "How do I register as a DRep?"}), ("POST", "/v1/search/code", None, {"query": "cardano cli transaction build"}),
    ("POST", "/v1/search/batch", None, {"searches": [{"query": "DRep", "method": "bm25", "limit": 2}, {"query": "CIP-30", "method": "identifier", "limit": 2}]}),
    ("GET", f"/v1/chunks/{C}/similar", None, None), ("GET", f"/v1/entries/{E}/related", None, None), ("GET", "/v1/cips/30", None, None),
    ("GET", f"/v1/entries/{E}/provenance", None, None), ("GET", f"/v1/chunks/{C}/provenance", None, None),
    ("GET", "/v1/sources/cips.cardano.org", None, None), ("GET", "/v1/freshness", None, None),
    ("GET", "/v1/capabilities", None, None), ("GET", "/v1/categories", None, None), ("GET", "/v1/tags", None, None), ("GET", "/v1/sources", None, None),
    ("GET", "/v1/vector-spaces", None, None), ("GET", "/v1/search-methods", None, None), ("GET", "/v1/schema", None, None),
    ("GET", "/v1/stats", None, None), ("GET", "/v1/coverage", None, None), ("GET", "/v1/quality", None, None), ("GET", "/v1/export", {"limit": 5}, None),
    ("GET", "/v1/health", None, None), ("GET", "/v1/ready", None, None), ("GET", "/v1/version", None, None),
    ("GET", "/openapi.json", None, None), ("GET", "/docs", None, None), ("GET", "/redoc", None, None), ("GET", "/metrics", None, None),
]


async def main(out):
    base = os.environ["KB_API_URL"].rstrip("/")
    full, read = os.environ["KB_API_KEY"], os.environ.get("KB_API_KEY_READ")
    async with httpx.AsyncClient(base_url=base, timeout=60) as c:
        emb = (await c.get(f"/v1/chunks/{C}", params={"include_embedding": "true"}, headers={"X-API-Key": full})).json()["data"]["embedding"]
        rows = []
        for method, path, params, body in CALLS:
            body = {"vector": emb, "limit": 5} if body == "VECTOR" else body
            t0 = time.perf_counter()
            r = await c.request(method, path, params=params, json=body, headers={"X-API-Key": full})
            ms = round((time.perf_counter() - t0) * 1000, 1)
            unauth = (await c.request(method, path, params=params, json=body)).status_code
            row = {"method": method, "path": path, "status": r.status_code, "ms": ms, "status_without_key": unauth,
                   "content_type": r.headers.get("content-type", "").split(";")[0], "request_id": bool(r.headers.get("x-request-id"))}
            if r.headers.get("content-type", "").startswith("application/json") and path not in ("/openapi.json",):
                j = r.json()
                row["has_data"] = "data" in j or "status" in j
                if isinstance(j, dict) and isinstance(j.get("data"), list):
                    row["items"] = len(j["data"])
            if read:
                row["status_read_scope"] = (await c.request(method, path, params=params, json=body, headers={"X-API-Key": read})).status_code
            rows.append(row)
    ok = [r for r in rows if r["status"] == 200]
    summary = {"routes_called": len(rows), "status_200": len(ok), "non_200": [f"{r['method']} {r['path']}={r['status']}" for r in rows if r["status"] != 200],
               "protected_routes_rejecting_anonymous": sum(r["status_without_key"] == 401 for r in rows),
               "public_routes": [r["path"] for r in rows if r["status_without_key"] == 200], "base_url": base}
    Path(out).write_text(json.dumps({"summary": summary, "results": rows}, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/ENDPOINT_VERIFICATION_RESULTS.json")
    asyncio.run(main(ap.parse_args().out))
