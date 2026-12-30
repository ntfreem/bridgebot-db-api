# Deployment guide

The **native** route (Python virtualenv + scripts in `scripts/native/`) is the primary, verified way to build and run the API.
Docker is optional (section 6).

The API is an independent service. It needs only the existing ParadeDB knowledge database (read-only) and the embedding model files.
It never writes, creates or alters database objects.

## 1. Database access (least privilege)
1. Review `sql/read_only_role.sql`, replace `<strong-random-password>` and `<database>`.
2. **With approval**, run it as a superuser on the knowledge database. It creates `bridgebot_kb_api` with `default_transaction_read_only`,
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
secret `KB_API_KEYS_JSON`). Changes to `KB_API_KEYS_FILE` apply on the next request without a restart (the file is re-read when it
changes; if a new version fails to load, the previous keys stay in force and an error is logged). Write the file atomically (write a temp
file, then rename). Rotate by adding a new key, distributing it, then removing/disabling the old record (`"disabled": true`).
`KB_API_KEYS_JSON` is read only at startup.

**Workspace keys from BridgeBot (spec 063).** BridgeBot issues a key for each workspace and stores its hash in the
`kb_api_keys` table of the knowledge database. The API looks a key up there when it isn't in the key file, on every request,
so keys created, replaced or revoked in BridgeBot apply at once. Grant the read-only role access once BridgeBot has created
the table: `GRANT SELECT ON public.kb_api_keys TO bridgebot_kb_api;` (also in `sql/read_only_role.sql`). Until then,
`/v1/ready` notes that only key-file keys work.

## 3. Configuration
All settings are environment variables with prefix `KB_` (see `.env.example`). `KB_DATABASE_URL` is required (no default).
Retrieval defaults (`KB_MIN_SIMILARITY=0.52`, `KB_SEARCH_CANDIDATES=40`, `KB_RRF_K=60`) reproduce BridgeBot; do not change them unless
BridgeBot changes. Keep `KB_EMBED_MODEL=BAAI/bge-small-en-v1.5` — the stored vectors were produced by this exact model (fastembed 0.9.1,
ONNX-Q); another model makes semantic search meaningless.

## 4. Native deployment (primary route)
Verified end to end from scratch in the build environment: `reports/logs/native_route_verification.txt`.

**Prerequisites:** Linux or macOS, Python ≥ 3.11 with `venv` (Debian/Ubuntu: `apt-get install python3-venv`), network access to the
database. No Docker, no compiler (all dependencies ship wheels for x86-64 and arm64).

```bash
git clone <repo> /opt/bridgebot-kb-api && cd /opt/bridgebot-kb-api
./scripts/native/install.sh                 # .venv, pinned requirements.txt (+ test deps unless SKIP_TEST_DEPS=1), model prefetch
$EDITOR .env                                # created from .env.example on first install (mode 600)
./scripts/native/run.sh                     # exec uvicorn app.main:app, graceful SIGTERM
curl localhost:8080/v1/ready
```
- `install.sh` variables: `PYTHON` (interpreter), `VENV` (default `.venv`), `KB_EMBED_CACHE` (model cache, default `.cache/fastembed`),
  `SKIP_TEST_DEPS=1` for production hosts. Set the same `KB_EMBED_CACHE` in `.env` and `KB_EMBED_LOCAL_FILES_ONLY=true` so the
  running API never downloads anything.
- `run.sh` variables: `ENV_FILE` (default `.env`), `UVICORN_EXTRA_ARGS` (e.g. `--workers 2`; each worker loads its own model copy).
- **As a service (systemd):** create user `kbapi`, put the configuration in `/etc/bridgebot-kb-api/env` (mode 600), then
  `sudo cp deploy/bridgebot-kb-api.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now bridgebot-kb-api`.
  The unit runs as non-root with `ProtectSystem=strict`, restarts on failure and allows 25 s for graceful shutdown.
- Put a TLS-terminating reverse proxy (nginx, Caddy, a cloud load balancer) in front; set `KB_ROOT_PATH` if served under a prefix.
- One process ≈ one model copy (≈150–250 MB, estimated, not measured under load). The rate limiter is per process; use a gateway limiter
  for global limits across processes or hosts.
- Upgrade: `git pull && ./scripts/native/install.sh && sudo systemctl restart bridgebot-kb-api`.

## 5. Development database and tests (native)
`scripts/native/fixture_db.sh` (Debian 12 / Ubuntu 22.04+, amd64/arm64, root) installs PostgreSQL 18 (PGDG), the official ParadeDB
pg_search 0.27.0 package and pgvector 0.8.x, configures `shared_preload_libraries='pg_search'`, port 55433, localhost only, and creates
database `kbfixture`. It is idempotent and reuses a server already running on the port.
```bash
sudo FIXTURE_ADMIN_PASSWORD=<local-pw> ./scripts/native/fixture_db.sh
export KB_FIXTURE_DIR=/authorised/path/cardano-kb-api-development-handover/test_fixture
FIXTURE_ADMIN_URL=postgresql://postgres:<local-pw>@127.0.0.1:55433/kbfixture FIXTURE_RO_PASSWORD=<ro-pw> ./scripts/restore_fixture.sh native
KB_TEST_DATABASE_URL=postgresql://bridgebot_kb_api:<ro-pw>@127.0.0.1:55433/kbfixture \
KB_HANDOVER_DIR=/authorised/path/cardano-kb-api-development-handover ./scripts/native/test.sh
```
`restore_fixture.sh` creates the `vector` extension before running the fixture (pg_search 0.27.0 requires it), runs
`fixture_checks.sql` and creates the read-only role. Other platforms: install the same three components manually, then run the same scripts.

## 6. Docker (optional)
```bash
cp .env.example .env            # fill in placeholders
docker compose up -d --build    # API only; model baked into the image; binds 127.0.0.1:8080
docker compose -f docker-compose.test.yml up -d kb-fixture-db && ./scripts/restore_fixture.sh docker
docker compose -f docker-compose.test.yml run --rm tests
```
Container: non-root, read-only root filesystem, no capabilities, health check on `/v1/health`, `KB_EMBED_LOCAL_FILES_ONLY=true`.
**Not built or run in the build environment** (no Docker available); treat as unverified until run on a Docker host.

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
The repository is Git-ready (`.gitignore` excludes secrets, fixtures, handover content and model caches). Push with your
Git host (e.g. "Save to GitHub"), then add CI that runs `scripts/native/fixture_db.sh`, `scripts/restore_fixture.sh native` and
`scripts/native/test.sh` against a fixture provided from a secure location (or the optional Docker test stack).
