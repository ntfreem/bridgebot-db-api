#!/usr/bin/env bash
# Native install (primary route, no Docker): Python virtualenv + pinned dependencies + embedding model prefetch.
#   ./scripts/native/install.sh            # creates .venv, installs runtime + test deps, downloads the model
# Env: PYTHON (default python3), VENV (default .venv), KB_EMBED_CACHE (default .cache/fastembed), SKIP_TEST_DEPS=1
set -euo pipefail
cd "$(dirname "$0")/../.."
PYTHON=${PYTHON:-python3}
VENV=${VENV:-.venv}
KB_EMBED_CACHE=${KB_EMBED_CACHE:-.cache/fastembed}

"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python >= 3.11 required")'
"$PYTHON" -c 'import ensurepip, venv' 2>/dev/null || { echo "Python venv support missing: install it (Debian/Ubuntu: apt-get install python3-venv)"; exit 1; }
[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r requirements.txt
[ "${SKIP_TEST_DEPS:-0}" = 1 ] || "$VENV/bin/pip" install -q -r requirements-test.txt

# Prefetch the existing query-embedding model so the API can run with KB_EMBED_LOCAL_FILES_ONLY=true (no outbound network).
KB_EMBED_CACHE="$KB_EMBED_CACHE" "$VENV/bin/python" - <<'EOF'
import os
from fastembed import TextEmbedding
m = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=os.environ["KB_EMBED_CACHE"])
v = next(iter(m.query_embed(["What is a DRep?"])))
print(f"model ready: {len(v)} dims, cache={os.environ['KB_EMBED_CACHE']}")
EOF
[ -f .env ] || { cp .env.example .env; chmod 600 .env; echo "created .env from .env.example - fill in KB_DATABASE_URL and the key store"; }
echo "install complete: $VENV"
