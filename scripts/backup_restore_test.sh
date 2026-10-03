#!/usr/bin/env bash
# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
#
# Backup and restore test (launch checklist: "a backup restores").
# 1. pg_dump the live database (custom format) into .data/backups/.
# 2. Restore it into a fresh database.
# 3. Prove the copy is the same: migration version, row counts of every table that matters,
#    row-level security still enabled with its policies, and a checksum of current observations.
# 4. Drop the scratch database. Exit non-zero on any difference.
set -euo pipefail
cd "$(dirname "$0")/.."
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p .data/backups
FILE=".data/backups/atlas-$STAMP.dump"
SCRATCH="atlas_restore_test"
psql_db() { docker compose exec -T db psql -U atlas_owner -d "$1" -At -v ON_ERROR_STOP=1 -c "$2"; }

docker compose exec -T db pg_dump -U atlas_owner -d atlas -Fc > "$FILE"
echo "backup: $FILE ($(du -h "$FILE" | cut -f1))"

psql_db postgres "DROP DATABASE IF EXISTS $SCRATCH" >/dev/null
psql_db postgres "CREATE DATABASE $SCRATCH" >/dev/null
docker compose exec -T db pg_restore -U atlas_owner -d "$SCRATCH" --no-owner --role=atlas_owner < "$FILE" 2>/tmp/atlas_restore.err || {
  # pg_restore exits non-zero for warnings it can ignore (for example extension comments);
  # anything else is a failure.
  if grep -v -E "already exists|must be owner of extension|COMMENT ON EXTENSION" /tmp/atlas_restore.err | grep -q ERROR; then
    cat /tmp/atlas_restore.err; exit 1
  fi
}

CHECK="
SELECT 'version', version_num FROM alembic_version
UNION ALL SELECT 'organizations', count(*)::text FROM organizations
UNION ALL SELECT 'users', count(*)::text FROM users
UNION ALL SELECT 'entities', count(*)::text FROM entities
UNION ALL SELECT 'series', count(*)::text FROM series
UNION ALL SELECT 'observations', count(*)::text FROM observations
UNION ALL SELECT 'signals', count(*)::text FROM signals
UNION ALL SELECT 'causal_edges', count(*)::text FROM causal_edges
UNION ALL SELECT 'investigations', count(*)::text FROM investigations
UNION ALL SELECT 'watchlists', count(*)::text FROM watchlists
UNION ALL SELECT 'audit_log', count(*)::text FROM audit_log
UNION ALL SELECT 'rls_tables', count(*)::text FROM pg_class WHERE relrowsecurity
UNION ALL SELECT 'policies', count(*)::text FROM pg_policies
UNION ALL SELECT 'observations_md5', md5(string_agg(series_id::text || period_start || coalesce(value::text, ''), ',' ORDER BY series_id, period_start)) FROM observations_current
ORDER BY 1"
LIVE=$(psql_db atlas "$CHECK")
COPY=$(psql_db "$SCRATCH" "$CHECK")
psql_db postgres "DROP DATABASE $SCRATCH" >/dev/null
if [ "$LIVE" != "$COPY" ]; then
  echo "RESTORE DIFFERS"; diff <(echo "$LIVE") <(echo "$COPY"); exit 1
fi
echo "restore verified:"
echo "$COPY" | sed 's/^/  /'
