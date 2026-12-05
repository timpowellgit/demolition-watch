#!/usr/bin/env bash
# The one scheduled job: ingest, assess, notify, verify freshness.
#
# Run daily from cron or a systemd timer, as the unprivileged user that owns
# the checkout. It refuses to overlap with itself, retries transient ingestion
# failures a bounded number of times, and exits non-zero when required work
# fails so the scheduler and the uptime check can see it.
set -euo pipefail

python_bin="${PYTHON:-python3}"
lock_file="${DW_LOCK_FILE:-/tmp/demolition-watch-daily.lock}"

exec 9>"$lock_file"
if ! flock -n 9; then
  echo "[daily] another run is already active; exiting" >&2
  exit 75
fi

started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
trap 'echo "[daily] FAILED at $(date -u +%Y-%m-%dT%H:%M:%SZ) (started $started)" >&2' ERR

attempt=1
until "$python_bin" -m demolition_watch ingest --refresh; do
  if [ "$attempt" -ge 3 ]; then
    echo "[daily] ingestion failed after $attempt attempts" >&2
    exit 1
  fi
  sleep $((attempt * 30))
  attempt=$((attempt + 1))
done

# Only assess and notify after a successful ingest. A partial import must never
# reach subscribers.
"$python_bin" -m demolition_watch assess
"$python_bin" -m demolition_watch notify

# Fail the job if the data is older than a day and a half.
"$python_bin" -m demolition_watch check --max-age-hours 36

echo "[daily] ok $started -> $(date -u +%Y-%m-%dT%H:%M:%SZ)"
