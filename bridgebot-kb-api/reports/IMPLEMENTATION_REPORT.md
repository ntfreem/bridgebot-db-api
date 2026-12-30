# IMPLEMENTATION_REPORT — cardano-kb-api 1.0.0

All figures below are measured results from this build environment (2026-12-15) unless stated otherwise. Evidence files are named in
each section. Nothing was run against production.

## 1. Application
**Architecture.** Existing BridgeBot application → existing ParadeDB → **cardano-kb-api** (FastAPI, read-only) → REST / OpenAPI 3.1.
One process: routers (`app/api/v1`) → shared repositories (parameterised SQL, `app/repositories`) and one shared search service
(`app/services/search.py`) → one asyncpg pool (`app/database/pool.py`). Authentication/authorisation (`app/security`), configuration
(`app/core/config.py`), errors, logging, metrics and rate limiting (`app/core`) are separate modules. No second database, no queue.

**Repository structure.** See `README.md` (app/, tests/, scripts/, sql/, docs/, reports/, Dockerfile, docker-compose.yml,
docker-compose.test.yml, pyproject.toml, requirements*.txt, .env.example, .gitignore, .dockerignore).

**Stack (pinned).** Python 3.11 (tested) / 3.12 (Docker image), FastAPI 0.141.1, Starlette 1.10.0, Pydantic 2.14.4, pydantic-settings
2.16.4, asyncpg 0.32.0, fastembed 0.9.1 (onnxruntime 1.32.0), prometheus-client 0.26.0, uvicorn 0.25.0; tests: pytest 9.2.0,
pytest-asyncio 1.4.0, httpx 0.28.1. Only pydantic-settings and prometheus-client were added beyond the handover's recommended set.

**Implemented functionality.** Resource retrieval (entries, parts, FAQs, tech notes, CIPs, batch, reconstruction), structured retrieval
(exact/identifier matching, 19 metadata filters, date ranges, batch, sorting, cursor pagination, field selection, aggregation), search
(exact, phrase, BM25 incl. AND/fuzzy/snippet, semantic, direct vector, hybrid, code, batch, similar passages, related entries), evidence
(entry/part provenance, source domains, freshness, citations), discovery (capabilities, search methods, vector spaces, categories, tags,
sources, logical schema), statistics (stats, coverage, quality, export in JSONL/CSV/BridgeBot version-1), operations (health, readiness,
version, Prometheus metrics, Swagger UI, ReDoc).

**Reused functionality.** BridgeBot's query sanitising, 157 stopwords, `paradedb.parse(lenient)` BM25, fastembed query embedding with the
6-decimal literal, cosine HNSW with `hnsw.iterative_scan = relaxed_order`, the 0.52 post-LIMIT floor, RRF (k = 60) with the priority boost
and stable ordering, the BM25 fallback; all 42 verified SQL queries (directly or with access predicates added); the existing BM25 and HNSW
indexes; the existing embedding model. No retrieval algorithm was replaced.

## 2. API coverage
| | Count |
|---|---|
| Proposed (40 versioned + 4 standard) | 44 |
| Implemented | **44** (40 versioned operations + `/openapi.json`, `/docs`, `/redoc`, `/metrics`) |
| Verified (automated tests + live HTTP sweep) | **44** — 49/49 repository pytest tests pass; 44/44 routes return 200 through the preview ingress; an independent QA regression suite (67 tests over the preview URL, incl. fuzzing and a rate-limit burst) passes 67/67 |
| Unsupported proposed endpoints | 0 |

Catalogue: `docs/API_GUIDE.md`, `reports/ENDPOINT_VERIFICATION_REPORT.md`. Interpretations: `GET /v1/sources/{id}` takes a source
**domain** (the database has no source table); `POST /v1/search/exact` covers both field equality and substring matching; identifier
search is `method=identifier` on `POST /v1/search`. Not built (no database support, documented in the capability registry): document
versions, passage offsets/anchors, publication/verification dates, source authority, reranking, tsvector full-text.

**OpenAPI.** 3.1.0, 41 operations with stable `operationId`s, summaries, descriptions, parameter descriptions, request examples, real
(truncated) fixture response examples for 39 operations, problem+json error responses, `X-API-Key`/Bearer security schemes
(`docs/openapi.json`). Swagger UI verified in a browser (44 operation blocks, Authorize button).

## 3. Database coverage
- **Compatibility:** PostgreSQL 18.7, pg_search 0.27.0 (same as production), pgvector 0.8.7 (production 0.8.6).
- **Schemas/tables:** `public.knowledge_sources_index`, `public.knowledge_chunks` (FK chunk → entry), 2 BM25 + 1 HNSW + 7 btree
  indexes, `vector(384)`. `ticket_agent_runs` is not accessed (not knowledge; not granted).
- **Capabilities:** 66 discovered (the handover's count is correct). 48 implemented and verified, 9 partially supported, 6 unsupported,
  3 unavailable; **57 exposed**, all 66 accounted for (`reports/API_CAPABILITY_REGISTRY.json`, `API_CAPABILITY_COVERAGE.csv`,
  `CAPABILITY_COVERAGE_REPORT.md`; served by `GET /v1/capabilities`).
- **Verified SQL queries:** 42/42 executed successfully on the fixture as the read-only role; 41 mapped to API operations, 1 (SRCH-06,
  raw Tantivy field/boost syntax) deliberately not exposed because BridgeBot sanitising strips that syntax (`reports/VERIFIED_QUERY_RESULTS.json`).
- **Fixture restoration:** restored and verified, with one correction (vector extension must exist before pg_search). All handover
  expectations met (`reports/FIXTURE_RESTORATION_REPORT.md`).

## 4. Retrieval verification (`reports/RETRIEVAL_VERIFICATION_REPORT.md`)
| Item | Result |
|---|---|
| BM25 vs reference implementation | 62/62 identical (ids, order, scores) |
| Semantic/vector vs reference | 62/62 identical |
| Hybrid vs reference | 62/62 identical |
| vs production-derived expectations (overlap@10) | BM25 0.954, vector 0.964, hybrid 0.940 (handover script on the same DB: 0.954 / 0.977 / 0.950) |
| Embedding compatibility | cosine vs reference query vectors: min 0.999981, mean 0.999992 (62 queries); stored vectors 2,715 × 384-d, one model |
| Reconstruction | 207/207 complete; overlap merge equals stored text 207/207 |
| Latency (in-pod HTTP, p50/p95 ms) | BM25 10/87, semantic 20/101, vector 7/81, hybrid 87/99; preview ingress 34–235 ms per route |

## 5. Security
- **Authentication:** API keys `ckb_<id>_<secret>`, SHA-256 hashed store, constant-time comparison, expiry and disable flags, header or
  Bearer. Tested: missing/invalid/expired keys → 401 on all 38 protected routes.
- **Authorisation:** scopes `kb.read`, `kb.internal`, `kb.restricted`, `kb.export`, `kb.admin` (handover security report); keys bound to
  workspaces. Data class computed in SQL from the stored row; predicate applied inside every candidate query, statistics, tags, similarity
  and exports; unclassifiable rows are denied; client filters only narrow; restricted ids return 404.
- **Isolation tests (all pass):** restricted/internal records absent for `kb.read` from direct reads, search (6 query × method pairs incl.
  exact and vector with the restricted record's own embedding), similarity, related entries, tags, stats/coverage/quality counts and export;
  workspace isolation (other workspace sees 0; non-granted `instance_id` → 403).
- **Read-only database:** dedicated `cardano_kb_api` role (`sql/read_only_role.sql`) executed on the fixture; API uses it; writes fail.
  Each request also runs in a READ ONLY transaction with a statement timeout. Production permission changes were **not** executed.
- **Rate limiting & limits:** per-key token bucket (429 + Retry-After, tested), 16 KB body limit (413, tested), query/limit/batch/export caps.
- **Secrets:** none in the repository; `.env.example` uses placeholders; key store mounted as a secret; logs never contain keys, query text
  or content; errors never contain SQL or DSNs (tested).
- **Result:** 13 security tests in `tests/test_security.py` pass.

## 6. Deployment
The **native route is primary** (round-2 requirement); Docker is optional. Evidence: `reports/logs/native_route_verification.txt`.

| Item | Status |
|---|---|
| Native build | **Verified from scratch**: `scripts/native/install.sh` on a clean copy of the repo (system Python 3.11 + `python3-venv`) — venv, pinned deps, model prefetch, rc=0 in 28.7 s |
| Native run | **Verified**: `scripts/native/run.sh` — health 200, docs 200, 401 without key, search/stats correct, graceful SIGTERM shutdown |
| Native tests | **Verified**: `scripts/native/test.sh` in the fresh venv — 49 passed |
| Native dev database | **Verified from scratch** after a pod restart wiped all system packages: `scripts/native/fixture_db.sh` (29 s) + `scripts/restore_fixture.sh native` (1.4 s), all fixture checks as expected |
| Service unit | `deploy/cardano-kb-api.service` (systemd) provided — **not exercised** (no systemd in the container) |
| Docker build (optional) | **Not executed** — Docker is not available here. `Dockerfile`, `docker-compose.yml`, `docker-compose.test.yml` provided but unverified |
| Preview deployment | uvicorn under supervisor, mounted at `/api` of the preview host via `backend/server.py`; fixture DB under supervisor |
| Config | env vars `KB_*` (`.env.example`); `KB_DATABASE_URL` required |
| DB connection | existing ParadeDB, read-only role, TLS (`KB_DB_SSL`), pool 1–10, connect 5 s, statement 5 s |
| Embedding | fastembed 0.9.1 + ONNX model (~67 MB) prefetched by `install.sh` (or baked into the image); `KB_EMBED_LOCAL_FILES_ONLY=true` in production |
| Health/readiness | `/v1/health` 200; `/v1/ready` 200 with all checks true; 503 while the DB is down and automatic recovery without restart — verified twice (supervisor stop/start, and the native run started before the DB existed) |

## 7. Engineering assessment
**Implemented and verified:** everything in §2 (44 routes), §4 and §5 on the restored fixture.

**Incomplete / unverifiable here:** the optional Docker image build and compose stacks (no Docker); the systemd unit (no systemd); TLS to the database (fixture is local);
behaviour against the production database and production data volumes; memory use of the embedder under load (not measured);
multi-replica rate limiting (in-process limiter only); the 63 excluded production entries (customer ticket solutions, tech notes) —
isolation was verified on the 6 labelled synthetic substitutes only.

**Limitations:** dates are text (cast for filters, no index); list cursors are offset-based (≤ 10,000); code search and CIP lookup are
heuristics; identifier search is token-based; chunk provenance is inherited (no offsets); BridgeBot has no tie-breaker
(`profile=deterministic` available); relevance judgments remain unvalidated; scores are not confidences.

**Problems discovered:** (1) fixture extension order bug (pg_search requires vector first); (2) server-side access predicates changed the
vector plan from HNSW to an exact sort, diverging from BridgeBot in the tail ranks and making near-duplicate detection 3.6 s — fixed with
`SET LOCAL enable_sort = off` in vector transactions (parity 62/62, 41 ms); (3) the handover's open question on pg_search privileges is
answered: `USAGE` on schema `paradedb` suffices on 0.27.0.

**Decisions made without explicit guidance:** uploaded documents classified `kb.internal` (not covered by the access matrix); customer
conversations also detected by `[DSC]` / `Conversation with` titles and any `zendesk*` tag (fail-closed superset of BridgeBot's rule);
similar/related search excludes inactive entries (verified queries SRCH-11/12 did not); pgvector 0.8.7 chosen as closest to 0.8.6;
native packages instead of the Docker image (and, per round 2, the native route made primary); the API is exposed in this pod under `/api` only for browsing the docs.

**Remaining blockers before production:** approval and execution of `sql/read_only_role.sql` on production; TLS or private networking
for ParadeDB (handover finding S2); (optional) a Docker build on a Docker host; issuing production API keys; a stable restricted-data
marker in the schema is recommended (classification relies on conventions).
