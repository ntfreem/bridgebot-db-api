#!/usr/bin/env python3
"""Retrieval verification against (1) the handover reference implementation (tools/reference_search.py) run on the same
database and (2) the production-derived parity fixtures (benchmarks/RETRIEVAL_PARITY_FIXTURES.json). Also checks query
embedding compatibility against benchmarks/query_vectors.json and records API latency.

Usage: KB_DATABASE_URL=... KB_HANDOVER_DIR=... KB_API_URL=http://localhost:8001/api KB_API_KEY=<full-scope key> \
       KB_EMBED_CACHE=... python scripts/verify_retrieval.py --out reports/RETRIEVAL_VERIFICATION_RESULTS.json
"""
import argparse
import asyncio
import importlib.util
import json
import os
import statistics
import time
from pathlib import Path

import asyncpg
import httpx
import numpy as np

FIX = "11111111-2222-4333-8444-555555555555"


def load_reference(hand: Path):
    spec = importlib.util.spec_from_file_location("reference_search", hand / "tools" / "reference_search.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def post(api, path, body):
    for _ in range(20):
        r = await api.post(path, json=body)
        if r.status_code != 429:
            r.raise_for_status()
            return r
        await asyncio.sleep(float(r.headers.get("Retry-After", "1")))
    r.raise_for_status()


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))], 1) if xs else None


def tie_equal(a: list[dict], b: list[dict], score: str, nd: int = 4) -> bool:
    """Same ids and same score sequence: orders may differ only within tied scores."""
    if [x["id"] for x in a] == [x["id"] for x in b]:
        return True
    if {x["id"] for x in a} != {x["id"] for x in b}:
        return False
    return [round(x[score], nd) for x in a] == [round(x[score], nd) for x in b]


async def main(out: str):
    hand = Path(os.environ["KB_HANDOVER_DIR"])
    ref = load_reference(hand)
    cases = json.loads((hand / "benchmarks" / "RETRIEVAL_PARITY_FIXTURES.json").read_text())["cases"]
    qvecs = json.loads((hand / "benchmarks" / "query_vectors.json").read_text())["queries"]
    conn = await asyncpg.connect(os.environ["KB_DATABASE_URL"])
    await conn.execute("SET paradedb.planner_warnings = off")
    api = httpx.AsyncClient(base_url=os.environ["KB_API_URL"], headers={"X-API-Key": os.environ["KB_API_KEY"]}, timeout=60)
    from fastembed import TextEmbedding
    emb = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=os.environ.get("KB_EMBED_CACHE", ".cache/fastembed"))
    rows, lat = [], {"bm25": [], "semantic": [], "vector": [], "hybrid": []}
    for case in cases:
        q, qid = case["query"], case["qid"]
        refres = await ref.search(conn, FIX, q)
        refmap = {"bm25": [{"id": r["id"], "bm25_score": r["bm25_score"]} for r in refres["bm25"]],
                  "vector": [{"id": r["id"], "similarity": r["similarity"]} for r in refres["vector"]],
                  "hybrid": [{"id": r["id"], "rrf": r["rrf"] * (1 + 0.1 * (r.get("priority") or 0))} for r in refres["hybrid"]]}
        got = {}
        for method, path, body in (("bm25", "/v1/search/bm25", {"query": q, "limit": 40}),
                                   ("vector", "/v1/search/semantic", {"query": q, "limit": 40}),
                                   ("hybrid", "/v1/search/hybrid", {"query": q, "limit": 50})):
            t0 = time.perf_counter()
            r = await post(api, path, {**body, "fields": ["identifiers", "scores"]})
            lat["semantic" if method == "vector" else method].append((time.perf_counter() - t0) * 1000)
            got[method] = [{"id": h["chunk_id"], "bm25_score": h["scores"]["bm25"], "similarity": h["scores"]["similarity"],
                            "rrf": h["scores"]["hybrid"]} for h in r.json()["data"]]
        t0 = time.perf_counter()
        rv = await post(api, "/v1/search/vector", {"vector": [float(x) for x in qvecs[qid]["vector"].strip("[]").split(",")], "limit": 40,
                                                   "fields": ["identifiers", "scores"]})
        lat["vector"].append((time.perf_counter() - t0) * 1000)
        direct = [h["chunk_id"] for h in rv.json()["data"]]
        fresh = next(iter(emb.query_embed([q])))
        refv = np.array([float(x) for x in qvecs[qid]["vector"].strip("[]").split(",")])
        cos = float(np.dot(fresh, refv) / (np.linalg.norm(fresh) * np.linalg.norm(refv)))
        row = {"qid": qid, "query": q, "embedding_cosine_vs_reference_vector": round(cos, 6)}
        for m, score in (("bm25", "bm25_score"), ("vector", "similarity"), ("hybrid", "rrf")):
            n = min(len(got[m]), len(refmap[m]))
            a, b = got[m][:n], refmap[m][:n]
            row[f"{m}_vs_reference"] = {"exact_order": [x["id"] for x in a] == [x["id"] for x in b] and len(got[m]) == min(len(refmap[m]), 50 if m == "hybrid" else 40),
                                        "equal_within_ties": tie_equal(a, b, score, 8 if m == "hybrid" else 4), "n_api": len(got[m]), "n_ref": len(refmap[m]),
                                        "top10_exact": [x["id"] for x in a[:10]] == [x["id"] for x in b[:10]]}
            got10 = [x["id"] for x in got[m] if not x["id"].startswith("syn-")][:10]
            want = case["fixture_expected"][m][:10]
            want10 = [x["id"] for x in want]
            row[f"{m}_vs_production_fixture_expected"] = {"overlap_at_10": len(set(got10) & set(want10)), "expected_n": len(want10),
                                                          "exact_order": got10 == want10}
            if m == "vector":
                sims = {x["id"]: x["similarity"] for x in got[m]}
                diffs = [abs(sims[w["id"]] - w["similarity"]) for w in want if w["id"] in sims]
                row["vector_similarity_max_abs_diff_vs_production"] = round(max(diffs), 5) if diffs else None
        row["direct_vector_equals_semantic"] = direct == [x["id"] for x in got["vector"]]
        row["direct_vector_top10_equals_semantic"] = direct[:10] == [x["id"] for x in got["vector"]][:10]
        rows.append(row)
    await conn.close()
    await api.aclose()

    def agg(key):
        xs = [r[key] for r in rows]
        return {"exact_order": sum(x["exact_order"] for x in xs), "equal_within_ties": sum(x.get("equal_within_ties", False) for x in xs),
                "top10_exact": sum(x["top10_exact"] for x in xs), "cases": len(xs)}

    def ov(key):
        xs = [r[key]["overlap_at_10"] / r[key]["expected_n"] for r in rows if r[key]["expected_n"]]
        return {"mean_overlap_at_10": round(statistics.mean(xs), 3) if xs else None,
                "exact_order_cases": sum(r[key]["exact_order"] for r in rows), "cases_with_expected": len(xs)}

    cos = [r["embedding_cosine_vs_reference_vector"] for r in rows]
    summary = {
        "vs_reference_implementation": {m: agg(f"{m}_vs_reference") for m in ("bm25", "vector", "hybrid")},
        "vs_production_fixture_expected": {m: ov(f"{m}_vs_production_fixture_expected") for m in ("bm25", "vector", "hybrid")},
        "embedding_compatibility": {"min_cosine": round(min(cos), 6), "mean_cosine": round(statistics.mean(cos), 6), "queries": len(cos)},
        "vector_similarity_max_abs_diff_vs_production": max((r["vector_similarity_max_abs_diff_vs_production"] or 0) for r in rows),
        "direct_vector_equals_semantic_cases": sum(r["direct_vector_equals_semantic"] for r in rows),
        "direct_vector_top10_equals_semantic_cases": sum(r["direct_vector_top10_equals_semantic"] for r in rows),
        "api_latency_ms": {m: {"p50": pct(v, 50), "p95": pct(v, 95), "max": round(max(v), 1), "n": len(v)} for m, v in lat.items()},
    }
    Path(out).write_text(json.dumps({"summary": summary, "cases": rows}, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/RETRIEVAL_VERIFICATION_RESULTS.json")
    asyncio.run(main(ap.parse_args().out))
