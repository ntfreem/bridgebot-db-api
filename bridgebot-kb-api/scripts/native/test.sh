#!/usr/bin/env bash
# Run the automated tests natively against the restored fixture (never production).
#   KB_TEST_DATABASE_URL=postgresql://bridgebot_kb_api:<pw>@127.0.0.1:55433/kbfixture ./scripts/native/test.sh
# Optional: KB_HANDOVER_DIR for the parity test, KB_EMBED_CACHE for the model cache.
set -euo pipefail
cd "$(dirname "$0")/../.."
VENV=${VENV:-.venv}
: "${KB_TEST_DATABASE_URL:?set KB_TEST_DATABASE_URL to the restored fixture}"
export KB_EMBED_CACHE=${KB_EMBED_CACHE:-.cache/fastembed}
exec "$VENV/bin/python" -m pytest -p no:cacheprovider "$@"
