#!/usr/bin/env bash
# Back up the database and private evidence, encrypt them, and optionally copy
# them offsite. A backup is not real until it has been restored once; see
# scripts/restore_drill.sh.
#
# Usage:
#   DATABASE_URL=postgresql://... scripts/backup_database.sh <directory>
#
# Optional:
#   AGE_RECIPIENT=age1...   encrypt every archive with age (recommended)
#   RCLONE_REMOTE=r2:dw    rclone destination to copy to (encrypted files only)
#   DW_DATA_DIR=./data     where documents and snapshots live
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
if [ -n "${RCLONE_REMOTE:-}" ] && [ -z "${AGE_RECIPIENT:-}" ]; then
  echo "refusing to upload unencrypted archives: set AGE_RECIPIENT" >&2
  exit 2
fi

data_dir="${DW_DATA_DIR:-./data}"
mkdir -p "$destination"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
dump="$destination/demolition-watch-$stamp.dump"
evidence="$destination/demolition-watch-evidence-$stamp.tar.gz"

pg_dump --format=custom --no-owner --no-privileges --file "$dump" "$DATABASE_URL"
pg_restore --list "$dump" > /dev/null

tar -czf "$evidence" -C "$data_dir" documents snapshots 2>/dev/null || true

files=("$dump" "$evidence")
if [ -n "${AGE_RECIPIENT:-}" ]; then
  command -v age > /dev/null || { echo "age is not installed" >&2; exit 2; }
  encrypted=()
  for file in "${files[@]}"; do
    [ -f "$file" ] || continue
    age --recipient "$AGE_RECIPIENT" --output "$file.age" "$file"
    rm -f "$file"
    encrypted+=("$file.age")
  done
  files=("${encrypted[@]}")
fi

sha256sum "${files[@]}" > "$destination/SHA256SUMS-$stamp"

if [ -n "${RCLONE_REMOTE:-}" ]; then
  command -v rclone > /dev/null || { echo "rclone is not installed" >&2; exit 2; }
  rclone copy --checksum "$destination" "$RCLONE_REMOTE" --include "*-$stamp*"
  rclone check "$destination" "$RCLONE_REMOTE" --include "*-$stamp*"
fi

find "$destination" -maxdepth 1 -type f -mtime +30 -delete

echo "backup written: ${files[*]}"
