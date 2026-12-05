#!/usr/bin/env bash
# Restore a backup into a disposable database and prove it is usable.
#
# The scratch database must be created beforehand; this script will not create
# or drop databases, so it cannot touch production by accident.
#
# Usage:
#   scripts/restore_drill.sh <backup.dump> <scratch-database-url>
#
# Then, if you are satisfied, drop the scratch database yourself.
set -euo pipefail

dump="${1:-}"
scratch="${2:-}"
if [ -z "$dump" ] || [ -z "$scratch" ]; then
  echo "usage: $0 <backup.dump> <scratch-database-url>" >&2
  exit 2
fi
if [ ! -f "$dump" ]; then
  echo "no such dump: $dump" >&2
  exit 2
fi
if [ "$dump" = "${DATABASE_URL:-}" ]; then
  echo "refusing to restore into the dump path" >&2
  exit 2
fi

echo "restoring $dump"
pg_restore --no-owner --no-privileges --dbname "$scratch" "$dump"

echo "verifying"
psql "$scratch" -v ON_ERROR_STOP=1 <<'SQL'
select 'properties' as table_name, count(*) from property
union all select 'applications', count(*) from application
union all select 'approvals', count(*) from demolition_approval
union all select 'assessments', count(*) from candidate_assessment
union all select 'documents', count(*) from document_evidence
order by 1;
SQL

echo "restore drill passed. Inspect the scratch database, then drop it yourself."
