"""Run independent imports on fresh connections with individual deadlines."""

import subprocess
import sys

from demolition_watch.sources.catalog import DATASET_ORDER


def refresh() -> list[str]:
    failed = []
    for source in DATASET_ORDER:
        print(f"Refreshing {source}", flush=True)
        try:
            subprocess.run([sys.executable, "-m", "demolition_watch", "ingest",
                            "--refresh", "--reuse-unchanged", "--only", source],
                           timeout=1200, check=True)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            print(f"::warning::{source} failed. Retaining its last successful import.", flush=True)
            failed.append(source)
    return failed


if __name__ == "__main__":
    refresh()
