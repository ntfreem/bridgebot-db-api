#!/usr/bin/env bash
# Run the API natively from the virtualenv created by install.sh.
#   ./scripts/native/run.sh                 # reads ./.env (or ENV_FILE=/path/.env)
set -euo pipefail
cd "$(dirname "$0")/../.."
VENV=${VENV:-.venv}
ENV_FILE=${ENV_FILE:-.env}
[ -f "$ENV_FILE" ] || { echo "missing $ENV_FILE (copy .env.example)"; exit 1; }
set -a; . "$ENV_FILE"; set +a
: "${KB_DATABASE_URL:?KB_DATABASE_URL must be set in $ENV_FILE}"
exec "$VENV/bin/uvicorn" app.main:app --host "${KB_API_HOST:-0.0.0.0}" --port "${KB_API_PORT:-8080}" \
  --proxy-headers --timeout-graceful-shutdown 20 --no-server-header ${UVICORN_EXTRA_ARGS:-}
