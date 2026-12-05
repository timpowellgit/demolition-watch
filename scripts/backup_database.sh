#!/usr/bin/env bash
# Back up the database in PostgreSQL's custom format and prove the archive is
# readable. A backup that has never been listed or restored is a guess.
#
# Usage:
#   DATABASE_URL=postgresql://... scripts/backup_database.sh /path/to/backups
#
# Keep backups encrypted and outside the database host. They contain
# subscriber email addresses.
set -euo pipefail

destination="${1:-}"
if [ -z "$destination" ]; then
  echo "usage: DATABASE_URL=... $0 <backup-directory>" >&2
  exit 2
fi
if [ -z "${DATABASE_URL:-}" ]; then
  echo "DATABASE_URL is required" >&2
  exit 2
fi

mkdir -p "$destination"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$destination/demolition-watch-$stamp.dump"

pg_dump --format=custom --no-owner --no-privileges --file "$file" "$DATABASE_URL"

# Fail loudly if the archive cannot be read back.
pg_restore --list "$file" > /dev/null

sha256sum "$file" > "$file.sha256"

# Keep 30 days; adjust deliberately, not silently.
find "$destination" -name 'demolition-watch-*.dump*' -type f -mtime +30 -delete

echo "backup written: $file"
echo "checksum:      $(cut -d' ' -f1 "$file.sha256")"
