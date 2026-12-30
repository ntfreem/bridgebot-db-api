# bridgebot-kb-api

**The knowledge base API for BridgeBot.** A read-only REST API that lets other agents and integrations search and read a
BridgeBot workspace's knowledge base (FAQs, web pages, documents, notes), with each workspace kept separate.

BridgeBot (repo `ican-group/discord-pro`) is a multi-tenant platform for AI support bots. Each workspace has its own
knowledge base, stored in BridgeBot's ParadeDB database (PostgreSQL + pg_search BM25 + pgvector). BridgeBot's own bot
reads that database directly. Everything else (GridScan, the ticket agent, MIEA tools, partner integrations) reads it
through this API:

```
BridgeBot (web app, Discord bot) ──read/write──► ParadeDB knowledge base ◄──read-only── bridgebot-kb-api ◄──API key── other agents
       │ issues one key per workspace (API Keys page)        ▲ kb_api_keys table              │
       └──────────────────────────────────────────────────────┘                                └─ sees only that key's workspace
```

**What it gives an agent**
- **Search**, using the same retrieval as BridgeBot's bot: hybrid (BM25 + vector, RRF), BM25, semantic, exact,
  phrase, code and direct-vector search.
- **Reading**: entries and their parts, provenance and citations, freshness, categories, tags, sources, statistics,
  and export.
- **Separation by workspace**: every query is limited to the workspaces the API key is bound to. Other workspaces'
  entries are refused (403) or invisible (404). Customer-ticket content needs a separate scope.

**API keys**
- BridgeBot creates a key for each new workspace, and admins add, replace or revoke keys on BridgeBot's API Keys page.
  Keys are stored hashed in the `kb_api_keys` table, which this API reads on every request, so changes apply without a
  restart.
- Operator keys can also come from a key file or `KB_API_KEYS_JSON` (`scripts/generate_api_key.py`).
- Send the key as `X-API-Key: bbkb_<key_id>_<secret>`.

**Running it**
- **With BridgeBot (development):** BridgeBot's `docker-compose.yml` builds this folder from a sibling checkout
  (`../bridgebot-db-api/bridgebot-kb-api`), creates the read-only database login and serves the API on
  `127.0.0.1:8090`.
- **On its own:** see *Build and run natively* below, or `docs/DEPLOYMENT.md`.
- **Never writes:** the API never changes the knowledge base. It uses a read-only login, inside read-only
  transactions.

**Reference**
- Swagger UI `/docs`, ReDoc `/redoc`, OpenAPI `/openapi.json` (static copy: `docs/openapi.json`), Prometheus `/metrics`.
- 40 versioned operations plus 4 standard routes. The capability catalogue is at `GET /v1/capabilities`.
- Guides: `docs/API_GUIDE.md` (calling the API) and `docs/DEPLOYMENT.md` (running it).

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
scripts/               native install/run/test/fixture-db (scripts/native), fixture restore, key generation, verification and report generators
deploy/                systemd unit for the native deployment
sql/read_only_role.sql least-privilege database role
docs/                  API guide, deployment guide, OpenAPI document
reports/               verification reports and capability registry
```

## Build and run natively (primary route — no Docker needed)
Requirements: Python ≥ 3.11 with `venv` (Debian/Ubuntu: `apt-get install python3-venv`), network access to the existing ParadeDB.
```bash
./scripts/native/install.sh                 # .venv + pinned dependencies + embedding model prefetch; creates .env from .env.example
$EDITOR .env                                # KB_DATABASE_URL (read-only role), KB_DB_SSL, KB_API_KEYS_FILE, ...
.venv/bin/python scripts/generate_api_key.py --key-id local1 --scopes kb.read,kb.internal \
    --instance-ids <workspace-id> --append .secrets/api_keys.json              # prints the raw key once
./scripts/native/run.sh                     # uvicorn on KB_API_HOST:KB_API_PORT (default 0.0.0.0:8080)
curl -H "X-API-Key: <key>" -X POST localhost:8080/v1/search -H 'Content-Type: application/json' -d '{"query":"What is a DRep?","limit":5}'
```
As a service: `deploy/bridgebot-kb-api.service` (systemd). Full guide: `docs/DEPLOYMENT.md`.

## Development database and tests (native)
```bash
sudo FIXTURE_ADMIN_PASSWORD=<local-pw> ./scripts/native/fixture_db.sh       # PostgreSQL 18 + pg_search 0.27.0 + pgvector 0.8.x on 127.0.0.1:55433
KB_FIXTURE_DIR=/authorised/path/.../test_fixture FIXTURE_ADMIN_URL=postgresql://postgres:<local-pw>@127.0.0.1:55433/kbfixture \
FIXTURE_RO_PASSWORD=<ro-pw> ./scripts/restore_fixture.sh native             # restore + checks + read-only role
KB_TEST_DATABASE_URL=postgresql://bridgebot_kb_api:<ro-pw>@127.0.0.1:55433/kbfixture \
KB_HANDOVER_DIR=/authorised/path/cardano-kb-api-development-handover ./scripts/native/test.sh   # never production
```
This whole route was verified from scratch in the build environment (`reports/logs/native_route_verification.txt`).

## Docker (optional)
For development alongside BridgeBot, use BridgeBot's `docker-compose.yml`, which builds and runs this API next to its
databases. The compose file here runs the API on its own against an existing database:
`Dockerfile`, `docker-compose.yml` (API only) and `docker-compose.test.yml` (isolated fixture DB + tests). The `Dockerfile` (target
`base`) is built and run by BridgeBot's compose file. The two compose files here haven't been verified.

## Confidential material
The development fixture and the handover package are **not** part of this repository (see `.gitignore`). Keep them at an authorised
local path and pass them via `KB_FIXTURE_DIR` / `KB_HANDOVER_DIR`.

## Documentation
- `docs/API_GUIDE.md` — authentication, scopes, endpoints, filters, pagination, scores, errors, limitations
- `docs/DEPLOYMENT.md` — configuration, read-only role, native deployment (primary) and systemd, optional Docker, operations
- `reports/IMPLEMENTATION_REPORT.md` — mandatory implementation report
- `reports/FIXTURE_RESTORATION_REPORT.md`, `reports/RETRIEVAL_VERIFICATION_REPORT.md`, `reports/ENDPOINT_VERIFICATION_REPORT.md`,
  `reports/CAPABILITY_COVERAGE_REPORT.md`, `reports/API_CAPABILITY_REGISTRY.json`, `reports/API_CAPABILITY_COVERAGE.csv`
