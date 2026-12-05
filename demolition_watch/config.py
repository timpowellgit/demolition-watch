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

# Public base URL, used for canonical links, sitemap and email links.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")

# Outbound email. Without SMTP_HOST, messages are written to data/outbox and
# logged instead of sent, so development never emails a real person.
SMTP_HOST = os.environ.get("DW_SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("DW_SMTP_PORT", "587"))
SMTP_USER = os.environ.get("DW_SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("DW_SMTP_PASSWORD", "")
MAIL_FROM = os.environ.get("DW_MAIL_FROM", "Demolition Watch <alerts@localhost>")

# Signing key for session cookies and unsubscribe tokens. A random local
# default keeps development working; production must set a real secret.
SECRET_KEY = os.environ.get("DW_SECRET_KEY", "dev-only-insecure-secret")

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
