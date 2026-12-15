# cardano-kb-api

Standalone, read-only REST API (OpenAPI 3.1) over the **existing** Cardano knowledge base in ParadeDB
(PostgreSQL 18 + pg_search 0.27 BM25 + pgvector). It exposes the existing entries, parts, provenance, statistics and the existing
BridgeBot retrieval (BM25, semantic, direct vector, hybrid RRF) without changing the knowledge application or its database.

- **Swagger UI** `/docs` · **ReDoc** `/redoc` · **OpenAPI** `/openapi.json` (static copy: `docs/openapi.json`) · **Metrics** `/metrics`
- 40 versioned operations + 4 standard routes; capability catalogue at `GET /v1/capabilities` (66 capabilities accounted for)
- Scoped API keys bound to workspaces; restricted knowledge filtered **inside** every candidate query
- Verified on the restored development fixture: 49/49 tests, 42/42 catalogue queries, 62/62 retrieval parity with the reference implementation

## Repository layout
```
app/
  main.py              application factory, middleware (request id, body limit, metrics, logs), docs
  api/v1/              routers: resources, search, discovery+statistics, ops
  core/                config (env), errors (RFC 9457), logging (JSON), metrics (Prometheus), rate limiter
  database/pool.py     asyncpg pool: read-only transactions, statement timeout, error mapping, readiness checks
  repositories/        parameterised SQL (verified queries RES/SRCH/STR/ANL) + shared filter/access fragments
  services/            search service (BridgeBot algorithm), embedder (fastembed), presenters, catalog
  security/            API-key auth + scopes, server-side data classification
  schemas/             Pydantic v2 request/response models
  data/                capability registry and OpenAPI response examples (generated)
tests/                 pytest integration tests against the fixture
scripts/               fixture restore, key generation, verification and report generators
sql/read_only_role.sql least-privilege database role
docs/                  API guide, deployment guide, OpenAPI document
reports/               verification reports and capability registry
```

## Quick start (local)
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-test.txt
cp .env.example .env                       # fill in placeholders; see docs/DEPLOYMENT.md
python scripts/generate_api_key.py --key-id local1 --scopes kb.read,kb.internal \
    --instance-ids <workspace-id> --append .secrets/api_keys.json          # prints the raw key once
set -a; . ./.env; set +a
uvicorn app.main:app --host 0.0.0.0 --port 8080
curl -H "X-API-Key: <key>" -X POST localhost:8080/v1/search -H 'Content-Type: application/json' -d '{"query":"What is a DRep?","limit":5}'
```

## Docker
```bash
docker compose up -d --build                 # API only; connects to the existing ParadeDB via KB_DATABASE_URL
```
Development stack with an isolated fixture database: see `docker-compose.test.yml` and `docs/DEPLOYMENT.md`.

## Tests
```bash
export KB_TEST_DATABASE_URL=postgresql://cardano_kb_api:<pw>@127.0.0.1:55433/kbfixture   # restored fixture, never production
export KB_HANDOVER_DIR=/authorised/path/cardano-kb-api-development-handover              # optional: parity test
pytest
```

## Confidential material
The development fixture and the handover package are **not** part of this repository (see `.gitignore`). Keep them at an authorised
local path and pass them via `KB_FIXTURE_DIR` / `KB_HANDOVER_DIR`.

## Documentation
- `docs/API_GUIDE.md` — authentication, scopes, endpoints, filters, pagination, scores, errors, limitations
- `docs/DEPLOYMENT.md` — configuration, read-only role, Docker, local deployment, operations
- `reports/IMPLEMENTATION_REPORT.md` — mandatory implementation report
- `reports/FIXTURE_RESTORATION_REPORT.md`, `reports/RETRIEVAL_VERIFICATION_REPORT.md`, `reports/ENDPOINT_VERIFICATION_REPORT.md`,
  `reports/CAPABILITY_COVERAGE_REPORT.md`, `reports/API_CAPABILITY_REGISTRY.json`, `reports/API_CAPABILITY_COVERAGE.csv`
