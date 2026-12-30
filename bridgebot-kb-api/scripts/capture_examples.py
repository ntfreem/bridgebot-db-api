#!/usr/bin/env python3
"""Capture real (truncated) responses from a running API on the fixture as OpenAPI response examples.
Usage: KB_API_URL=... KB_API_KEY=<full key> python scripts/capture_examples.py"""
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify_endpoints import CALLS, C  # noqa: E402

SKIP = {"/openapi.json", "/docs", "/redoc", "/metrics", "/v1/export"}


def shrink(x, depth=0):
    if isinstance(x, dict):
        return {k: shrink(v, depth + 1) for k, v in x.items()}
    if isinstance(x, list):
        if x and all(isinstance(v, float) for v in x):
            return x[:4] + ["..."] if len(x) > 4 else x
        return [shrink(v, depth + 1) for v in x[:2]]
    if isinstance(x, str) and len(x) > 240:
        return x[:240] + "…"
    return x


async def main():
    spec_ops = {}
    from app.main import app  # noqa
    for path, item in app.openapi()["paths"].items():
        for method, op in item.items():
            spec_ops[(method.upper(), path)] = op["operationId"]
    out = {}
    async with httpx.AsyncClient(base_url=os.environ["KB_API_URL"].rstrip("/"), headers={"X-API-Key": os.environ["KB_API_KEY"]}, timeout=60) as c:
        emb = (await c.get(f"/v1/chunks/{C}", params={"include_embedding": "true"})).json()["data"]["embedding"]
        for method, path, params, body in CALLS:
            if path in SKIP:
                continue
            body = {"vector": emb, "limit": 2} if body == "VECTOR" else body
            r = await c.request(method, path, params=params, json=body)
            template = next((p for (m, p) in spec_ops if m == method and _match(p, path)), None)
            if template and r.status_code == 200:
                out[spec_ops[(method, template)]] = shrink(r.json())
    (ROOT / "app" / "data" / "response_examples.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"captured {len(out)} examples")


def _match(template: str, path: str) -> bool:
    t, p = template.strip("/").split("/"), path.strip("/").split("/")
    return len(t) == len(p) and all(a == b or a.startswith("{") for a, b in zip(t, p))


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("KB_DATABASE_URL", "postgresql://placeholder@localhost/placeholder")
    asyncio.run(main())
