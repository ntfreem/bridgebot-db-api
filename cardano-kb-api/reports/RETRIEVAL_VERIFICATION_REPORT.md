# Retrieval verification report

Evidence: `reports/RETRIEVAL_VERIFICATION_RESULTS.json` (`scripts/verify_retrieval.py`), `tests/test_search.py`,
`reports/logs/parity_results_handover_script.json`. All runs: restored fixture, API over HTTP, full-scope key (all data classes, so the
access filter is permissive), 62 benchmark queries × methods.

## 1. Configuration verified against the reference implementation
| Parameter | Handover / `tools/reference_search.py` | API default | Status |
|---|---|---|---|
| BM25 query preparation | strip `+-!(){}[]^"~*?:\/`, keep `[A-Za-z0-9]+` len > 1, drop 157 stopwords | identical code (`app/services/search.py`) | same |
| BM25 call | `c.id @@@ paradedb.parse(q, lenient => true)`, `ORDER BY paradedb.score(c.id) DESC LIMIT 40` | identical | same |
| Embedding | fastembed 0.9.1 `BAAI/bge-small-en-v1.5` (Qdrant ONNX-Q), raw query, no prefix | identical, one model instance, bounded concurrency | same |
| Vector literal | 6 decimals | identical | same |
| Vector search | cosine `<=>`, `SET LOCAL hnsw.iterative_scan = relaxed_order`, filters inside, LIMIT 40 | identical (+ `SET LOCAL enable_sort = off`, see §4) | same |
| Similarity floor | 0.52 after LIMIT | 0.52 after LIMIT | same |
| Fusion | RRF k = 60 over both rankings, × (1 + 0.1 × priority), stable sort (no tie-break) | identical (`profile=bridgebot`) | same |
| Fallback | embedder unavailable → BM25 only | `degrade=true` → BM25 only, `meta.degraded=["vector"]` | same |

## 2. API vs reference implementation (same database)
| Method | exact order | equal within ties | top-10 exact |
|---|---|---|---|
| BM25 | **62 / 62** | 62 / 62 | 62 / 62 |
| Vector (semantic, text query) | **62 / 62** | 62 / 62 | 62 / 62 |
| Hybrid | **62 / 62** (first 50 = API max limit) | 62 / 62 | 62 / 62 |

Scores, ranks and identifiers are reproduced exactly; the API therefore reproduces existing retrieval behaviour.

## 3. API vs production-derived expectations (`RETRIEVAL_PARITY_FIXTURES.json`, `fixture_expected`)
| Method | mean overlap@10 | exact-order cases | handover script on the same DB |
|---|---|---|---|
| BM25 | 0.954 | 22 / 59 | 0.954 / 22 |
| Vector | 0.964 | 46 / 61 | 0.977 / 54 (uses the stored query vectors) |
| Hybrid | 0.940 | 22 / 62 | 0.950 / 26 |

Differences are inherent to the fixture, not the API: BM25 scores depend on whole-index statistics (207 vs 264 entries); HNSW is
approximate and the fixture graph differs from production. The handover script itself shows the same pattern. Vector similarities of
matching ids differ from production by at most **0.00073**.

## 4. Embedding compatibility
- 62/62 fresh query embeddings vs `benchmarks/query_vectors.json`: cosine **min 0.999981, mean 0.999992** (same model, ONNX runtime on
  aarch64 vs production x86 — tiny float differences).
- Direct vector search (`/v1/search/vector` with the reference vectors) equals semantic search top-10 in 52/62 cases and the full 40 in
  14/62. The remainder are tail differences caused by those ~1e-5 vector differences changing HNSW traversal.
- Stored vectors: 2,715, all 384-d, all `BAAI/bge-small-en-v1.5` (`GET /v1/vector-spaces`). Self-query similarity 1.0 (test).
- Incompatible vectors (wrong dimension, unknown vector space, NaN, zero vector) are rejected with 422 (tests).

## 5. Behaviour change found and corrected during verification
Adding the server-side access predicate (data class + workspace) made the planner estimate the candidate set as tiny and switch from the
HNSW index scan to an exact sort. Results were *more* exact but diverged from BridgeBot in 33/62 cases (ranks ≥ 30). The API now sets
`SET LOCAL enable_sort = off` inside vector transactions, which restores BridgeBot's HNSW candidate selection with filters applied during
the iterative scan (62/62 identical afterwards). The same setting cut `/v1/quality` near-duplicate detection from 3.6 s to 41 ms.

## 6. Other retrieval checks
| Check | Result |
|---|---|
| Metadata filters inside candidate queries (domain, group, entry ids) | tests pass; all hits satisfy the filter and limits are still filled |
| Restricted classes during candidate retrieval | restricted rows absent for `kb.read`, present for full scope (6 query/method pairs) |
| Phrase "plutus v3" | 5 parts (= SRCH-03 on production) |
| Identifier `govActionDeposit` | 4 parts (= SRCH-04 production row count) |
| Document reconstruction | 207/207 entries complete; overlap merge of parts equals `content.strip()` for 207/207 |

## 7. Latency (API over HTTP inside the pod, fixture, 62 queries)
| Method | p50 ms | p95 ms | max ms |
|---|---|---|---|
| BM25 | 10.2 | 87.2 | 93.6 |
| Semantic (incl. embedding) | 20.0 | 101.2 | 177.0 |
| Direct vector | 7.0 | 80.8 | 82.4 |
| Hybrid (incl. embedding) | 86.6 | 98.8 | 118.7 |
Through the public preview ingress every route answered in 34–235 ms (`reports/ENDPOINT_VERIFICATION_RESULTS.json`). Measurements are from
a shared development container and are indicative only.

## Limitations
- Relevance judgments in the handover are unvalidated; no relevance metric is claimed.
- BridgeBot has no tie-breaker; `profile=deterministic` adds `chunk_id` as the final sort key (differs only within ties).
- Parity is measured on the fixture, not production.
