"""Runtime configuration, read from the environment with local defaults."""

from __future__ import annotations

import os
import pathlib

from demolition_watch import __version__

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Owner connection: migrations and any DDL. Never used to serve requests.
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://demolition_watch:demolition_watch@localhost:55433/demolition_watch",
)

# Least-privilege runtime connection: read and write rows, no schema changes.
APP_DATABASE_URL = os.environ.get(
    "APP_DATABASE_URL",
    "postgresql://demolition_watch_app:demolition_watch_app_dev"
    "@localhost:55433/demolition_watch",
)

# Raw downloaded files and snapshots. Never committed; see .gitignore.
DATA_DIR = pathlib.Path(os.environ.get("DW_DATA_DIR", ROOT / "data"))
SNAPSHOT_DIR = DATA_DIR / "snapshots"

# Used in the User-Agent of every automated request. The City asks crawlers
# to identify themselves; see AGENTS.md.
CONTACT = os.environ.get("DW_CONTACT", "")


def user_agent() -> str:
    """Descriptive User-Agent. Never impersonate a browser."""
    suffix = f"; +{CONTACT}" if CONTACT else ""
    return (
        f"DemolitionWatch/{__version__} "
        f"(public-interest research{suffix})"
    )
