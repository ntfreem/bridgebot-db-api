#!/usr/bin/env bash
# Native ISOLATED development database (Debian 12 / Ubuntu 22.04+, amd64 or arm64, run as root):
# PostgreSQL 18 (PGDG) + pg_search 0.27.0 (official ParadeDB .deb) + pgvector 0.8.x, on 127.0.0.1:55433, database kbfixture.
# Idempotent: already-installed packages and an existing cluster are reused. Never point this at production.
#   sudo ./scripts/native/fixture_db.sh
# then:  KB_FIXTURE_DIR=... FIXTURE_ADMIN_URL=postgresql://postgres:<pw>@127.0.0.1:55433/kbfixture ./scripts/restore_fixture.sh native
set -euo pipefail
PG=18
PG_SEARCH=0.27.0
PORT=${FIXTURE_PORT:-55433}
ADMIN_PW=${FIXTURE_ADMIN_PASSWORD:?set FIXTURE_ADMIN_PASSWORD (local superuser password)}
. /etc/os-release
CODENAME=${VERSION_CODENAME:?}
ARCH=$(dpkg --print-architecture)

if ! dpkg -s "postgresql-$PG" >/dev/null 2>&1; then
  apt-get update -qq && apt-get install -y -qq curl ca-certificates gnupg >/dev/null
  install -d /usr/share/postgresql-common/pgdg
  curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc
  echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt $CODENAME-pgdg main" \
    > /etc/apt/sources.list.d/pgdg.list
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "postgresql-$PG" >/dev/null
fi
if ! dpkg -s "postgresql-$PG-pgvector" >/dev/null 2>&1; then
  # production runs pgvector 0.8.6: pick the newest 0.8.x build available
  VER=$(apt-cache madison "postgresql-$PG-pgvector" | awk '{print $3}' | grep '^0\.8\.' | head -1)
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --allow-downgrades "postgresql-$PG-pgvector${VER:+=$VER}" >/dev/null
fi
if ! dpkg -s "postgresql-$PG-pg-search" >/dev/null 2>&1; then
  DEB="postgresql-$PG-pg-search_${PG_SEARCH}-1PARADEDB-${CODENAME}_${ARCH}.deb"
  curl -fsSL -o "/tmp/$DEB" "https://github.com/paradedb/paradedb/releases/download/v$PG_SEARCH/$DEB"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "/tmp/$DEB" >/dev/null
fi

CONF=/etc/postgresql/$PG/main/postgresql.conf
sed -i "s/^#\?port = .*/port = $PORT/" "$CONF"
grep -q "^shared_preload_libraries = 'pg_search'" "$CONF" || echo "shared_preload_libraries = 'pg_search'" >> "$CONF"
grep -q "^listen_addresses = '127.0.0.1'" "$CONF" || echo "listen_addresses = '127.0.0.1'" >> "$CONF"

if pg_isready -q -h 127.0.0.1 -p "$PORT"; then
  echo "a server is already running on port $PORT; reusing it (restart it yourself if postgresql.conf changed)"
else
  pg_ctlcluster "$PG" main start
fi
su postgres -c "psql -p $PORT -qc \"ALTER USER postgres PASSWORD '$ADMIN_PW'\""
su postgres -c "psql -p $PORT -tAc \"SELECT 1 FROM pg_database WHERE datname='kbfixture'\"" | grep -q 1 || \
  su postgres -c "psql -p $PORT -qc 'CREATE DATABASE kbfixture'"
dpkg -l "postgresql-$PG" "postgresql-$PG-pgvector" "postgresql-$PG-pg-search" | awk '/^ii/{print $2, $3}'
echo "fixture server ready on 127.0.0.1:$PORT (database kbfixture)"
