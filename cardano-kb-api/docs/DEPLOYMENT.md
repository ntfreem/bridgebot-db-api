# Deployment guide

The API is an independent service. It needs only the existing ParadeDB knowledge database (read-only) and the embedding model files.
It never writes, creates or alters database objects.

## 1. Database access (least privilege)
1. Review `sql/read_only_role.sql`, replace `<strong-random-password>` and `<database>`.
2. **With approval**, run it as a superuser on the knowledge database. It creates `cardano_kb_api` with `default_transaction_read_only`,
   `statement_timeout=5s`, `CONNECT`, `USAGE` on `public` and `paradedb`, `SELECT` on the two knowledge tables only (no access to
   `ticket_agent_runs`). Verified on the fixture: pg_search 0.27.0 needs no further privileges.
3. Network: reach the database over TLS (`KB_DB_SSL=require` or `verify-full` + `KB_DB_SSL_ROOT_CERT`) or a private network. The handover
   reports production listening on `0.0.0.0:5433` without TLS — fix before exposing the API.
The API additionally opens every request in a `READ ONLY` transaction with `SET LOCAL statement_timeout`.

## 2. API keys
```bash
python scripts/generate_api_key.py --key-id partnerA --scopes kb.read --instance-ids <workspace-id> \
    --expires-at 2027-12-31T00:00:00Z --append /secure/api_keys.json
```
The raw key is printed once; only `key_sha256` is stored. Mount the file read-only and set `KB_API_KEYS_FILE` (or pass the JSON via the
secret `KB_API_KEYS_JSON`). Rotate by adding a new key, distributing it, then removing/disabling the old record (`"disabled": true`) and
restarting.

## 3. Configuration
All settings are environment variables with prefix `KB_` (see `.env.example`). `KB_DATABASE_URL` is required (no default).
Retrieval defaults (`KB_MIN_SIMILARITY=0.52`, `KB_SEARCH_CANDIDATES=40`, `KB_RRF_K=60`) reproduce BridgeBot; do not change them unless
BridgeBot changes. Keep `KB_EMBED_MODEL=BAAI/bge-small-en-v1.5` — the stored vectors were produced by this exact model (fastembed 0.9.1,
ONNX-Q); another model makes semantic search meaningless.

## 4. Docker (recommended)
```bash
cp .env.example .env            # fill in placeholders
docker compose up -d --build    # builds the image (model baked in), binds 127.0.0.1:8080
curl localhost:8080/v1/ready
```
- The image bakes the model into `/models/fastembed`; production runs with `KB_EMBED_LOCAL_FILES_ONLY=true` (no outbound network).
- Container: non-root, read-only root filesystem, no capabilities, health check on `/v1/health`, graceful SIGTERM (pool closed).
- Put a TLS-terminating reverse proxy in front; set `KB_ROOT_PATH` if served under a prefix.
- One uvicorn worker per container; scale with replicas. The rate limiter is per process — use a gateway limiter for global limits.
- Memory: the embedder needs roughly 150–250 MB (estimated, not measured under load); compose sets a 1 GB limit.

## 5. Without Docker
```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
set -a; . ./.env; set +a
uvicorn app.main:app --host "$KB_API_HOST" --port "$KB_API_PORT" --proxy-headers --timeout-graceful-shutdown 20
```

## 6. Development database (fixture)
```bash
export KB_FIXTURE_DIR=/authorised/path/cardano-kb-api-development-handover/test_fixture
export KB_HANDOVER_DIR=/authorised/path/cardano-kb-api-development-handover
docker compose -f docker-compose.test.yml up -d kb-fixture-db
./scripts/restore_fixture.sh docker            # creates vector before pg_search (fixture order bug), restores, checks, creates role
docker compose -f docker-compose.test.yml run --rm tests
```
Natively: install PostgreSQL 18, `postgresql-18-pg-search` 0.27.0 (ParadeDB release .deb), `postgresql-18-pgvector` 0.8.x, set
`shared_preload_libraries='pg_search'`, then `FIXTURE_ADMIN_URL=... ./scripts/restore_fixture.sh native`.

## 7. Operations
| Endpoint | Purpose |
|---|---|
| `GET /v1/health` | liveness (no dependencies) |
| `GET /v1/ready` | 200 when DB, pg_search, pgvector, BM25 and HNSW indexes are OK (`status=degraded` if the embedder is not loaded); 503 otherwise |
| `GET /v1/version` | API, PostgreSQL, pg_search, pgvector, model versions |
| `GET /metrics` | Prometheus: `kb_api_requests_total`, `kb_api_request_duration_seconds`, `kb_api_errors_total`, `kb_api_search_duration_seconds`, `kb_api_embedding_duration_seconds`, `kb_api_dependency_database_up`, `kb_api_dependency_embedder_loaded`, `kb_api_rate_limited_total` (requires `kb.admin`) |
Logs: one JSON object per line (request id, route, status, latency, key id). API keys, query text and document content are never logged.
If the database is down at start-up the API still starts, `/v1/ready` returns 503 and the pool is re-created on the next request.

## 8. Publishing the repository
The repository is Git-ready (`git init` done, `.gitignore` excludes secrets, fixtures, handover content and model caches). Push with your
Git host (e.g. "Save to GitHub"), then add CI that runs `docker compose -f docker-compose.test.yml run --rm tests` against a fixture
provided from a secure location.
