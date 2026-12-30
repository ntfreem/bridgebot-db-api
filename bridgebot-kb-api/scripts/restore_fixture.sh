#!/usr/bin/env bash
# Restore the development fixture into an ISOLATED database and create the read-only API role.
# Never run this against production.
#   ./scripts/restore_fixture.sh [native] # default: psql against $FIXTURE_ADMIN_URL (superuser of a local server, see scripts/native/fixture_db.sh)
#   ./scripts/restore_fixture.sh docker   # optional: docker-compose.test.yml (service kb-fixture-db)
# Requires KB_FIXTURE_DIR (folder holding test_fixture.sql and fixture_checks.sql).
set -euo pipefail
cd "$(dirname "$0")/.."
MODE=${1:-native}
: "${KB_FIXTURE_DIR:?set KB_FIXTURE_DIR}"
RO_PW=${FIXTURE_RO_PASSWORD:-fixture-ro-local-only}
mkdir -p reports/logs
if [ "$MODE" = docker ]; then
  PSQL="docker compose -f docker-compose.test.yml exec -T kb-fixture-db psql -U postgres -d kbfixture -v ON_ERROR_STOP=1"
  FIX=/fixture
else
  : "${FIXTURE_ADMIN_URL:?set FIXTURE_ADMIN_URL}"
  PSQL="psql $FIXTURE_ADMIN_URL -v ON_ERROR_STOP=1"
  FIX=$KB_FIXTURE_DIR
fi
if [ "$($PSQL -tAc "select to_regclass('public.knowledge_chunks') is not null")" = "t" ]; then
  echo "Fixture already restored."
else
  # Correction: pg_search 0.27.0 refuses CREATE EXTENSION pg_search unless the vector extension already exists
  # ("required extension \"vector\" is not installed"); test_fixture.sql creates them in the opposite order.
  $PSQL -c "CREATE EXTENSION IF NOT EXISTS vector"
  $PSQL -f "$FIX/test_fixture.sql" 2>&1 | grep -v '^COPY' | tee reports/logs/restore_output.log
fi
$PSQL -f "$FIX/fixture_checks.sql" 2>&1 | tee reports/logs/checks_output.log
# Read-only role (same statements as sql/read_only_role.sql, database name = kbfixture).
if [ "$($PSQL -tAc "select 1 from pg_roles where rolname='bridgebot_kb_api'")" != "1" ]; then
  sed -e "s/<strong-random-password>/$RO_PW/" -e "s/<database>/kbfixture/g" sql/read_only_role.sql | $PSQL -f -
fi
echo "Fixture ready. API DSN: postgresql://bridgebot_kb_api:<password>@<host>:<port>/kbfixture"
