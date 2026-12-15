# PRD — cardano-kb-api

## Original problem statement
Read /app/memory/product/requirements.md and build it: a standalone, secure, independently deployable FastAPI REST/OpenAPI 3.1 API
(`cardano-kb-api`) over the existing Cardano knowledge ParadeDB database (pg_search BM25, pgvector), reusing the existing retrieval
(BM25, vector, semantic, hybrid). Backend/API only; Swagger UI + ReDoc as UI. Repository at /app/cardano-kb-api; handover in /app/handover.

## Architecture
Existing ParadeDB (fixture: PostgreSQL 18.7 + pg_search 0.27.0 + pgvector 0.8.7, supervisor program `paradedb_fixture`, 127.0.0.1:55433)
→ cardano-kb-api (FastAPI, asyncpg read-only pool, fastembed BAAI/bge-small-en-v1.5) → REST/OpenAPI 3.1. Preview: /app/backend/server.py
mounts the app at /api (/api/docs, /api/redoc). Code changes in /app/cardano-kb-api need `supervisorctl restart backend`.

## User personas
Independent developers and automated consumers (LLM agents, partner apps) needing scoped, documented access to Cardano knowledge.

## Core requirements (static)
Database verification on restored fixture; read-only least-privilege access; 40 versioned + 4 standard routes; BridgeBot retrieval parity;
scoped API keys with restricted-knowledge isolation inside candidate queries; capability registry (66); OpenAPI 3.1 docs; Docker config;
tests; mandatory reports.

## Implemented (2026-12-15)
- Fixture restored natively (Docker unavailable) with one correction (vector before pg_search); 42/42 verified queries pass; read-only role verified
- 44/44 routes; scopes kb.read/internal/restricted/export/admin; workspace binding; RFC 9457 errors; rate limit; body/limit caps; JSON logs; Prometheus metrics
- Retrieval = reference implementation 62/62 for BM25, vector, hybrid; embedding cosine ≥ 0.99998
- Tests: 49/49 repo tests; 67/67 independent QA tests via preview URL
- Docs/reports: README, docs/API_GUIDE.md, docs/DEPLOYMENT.md, docs/openapi.json, reports/IMPLEMENTATION_REPORT.md, FIXTURE_RESTORATION_REPORT.md,
  RETRIEVAL_VERIFICATION_REPORT.md, ENDPOINT_VERIFICATION_REPORT.md, CAPABILITY_COVERAGE_REPORT.md, API_CAPABILITY_REGISTRY.json, API_CAPABILITY_COVERAGE.csv

- Round 2 (2026-12-15): native route made primary — scripts/native/{install,run,test,fixture_db}.sh, deploy/cardano-kb-api.service; verified from scratch (fixture DB rebuild, clean venv install, run, 49 tests); Docker optional

## Backlog
- P0 (before production): approve/run sql/read_only_role.sql on production; TLS/private network to ParadeDB; issue production keys (Docker build optional)
- P1: shared (gateway/Redis) rate limiting for multi-replica; measure embedder memory under load; CI pipeline running docker-compose.test.yml
- P2: schema-level restricted-data marker (with BridgeBot owners); keyset cursors for all sort orders; validated relevance judgments

## Next tasks
Push via "Save to GitHub"; run the Docker stack on a Docker host and record the build results in IMPLEMENTATION_REPORT §6.
