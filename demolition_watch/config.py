"""Runtime configuration, read from the environment with local defaults."""

from __future__ import annotations

import os
import pathlib

from demolition_watch import __version__

ROOT = pathlib.Path(__file__).resolve().parent.parent

# 'development' or 'production'. Production refuses to start on dev defaults.
ENVIRONMENT = os.environ.get("DW_ENVIRONMENT", "development").strip().lower()

# Read-only preview: no email, no subscriptions, no writes from the public site.
PREVIEW = os.environ.get("DW_PREVIEW", "0") == "1"

# Email is disabled until a provider is configured. The site hides the
# subscription form and the notify command reports that it is off.
EMAIL_ENABLED = os.environ.get("DW_EMAIL_ENABLED", "0") == "1"

# Owner connection: migrations and DDL only. Never used to serve requests.
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://demolition_watch:demolition_watch@localhost:55433/demolition_watch",
)

# Least-privilege runtime connection. There is no fallback to DATABASE_URL:
# production must supply this explicitly or refuse to start.
APP_DATABASE_URL = os.environ.get(
    "APP_DATABASE_URL",
    "postgresql://demolition_watch_app:demolition_watch_app_dev"
    "@localhost:55433/demolition_watch",
)

# Public base URL, used for canonical links, sitemap and email links.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")

# Outbound email. Without SMTP_HOST, messages are spooled to data/outbox.
SMTP_HOST = os.environ.get("DW_SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("DW_SMTP_PORT", "587"))
SMTP_USER = os.environ.get("DW_SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("DW_SMTP_PASSWORD", "")
MAIL_FROM = os.environ.get("DW_MAIL_FROM", "Demolition Watch <alerts@localhost>")

# Signing key for session cookies. The local default is deliberately obvious.
SECRET_KEY = os.environ.get("DW_SECRET_KEY", "dev-only-insecure-secret")

# Administrative access. Production requires ADMIN_PASSWORD_HASH; the plaintext
# ADMIN_PASSWORD exists for local development only and is rejected in production.
ADMIN_EMAIL = os.environ.get("DW_ADMIN_EMAIL", "operator@localhost")
ADMIN_PASSWORD = os.environ.get("DW_ADMIN_PASSWORD", "")
ADMIN_PASSWORD_HASH = os.environ.get("DW_ADMIN_PASSWORD_HASH", "")

# Uploaded documents are private working files, never committed.
DATA_DIR = pathlib.Path(os.environ.get("DW_DATA_DIR", ROOT / "data"))
DOCUMENT_DIR = DATA_DIR / "documents"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

# Optional Google Maps key for the Street View panel. Public by design; the key
# is restricted by referrer and API in infra/google. Empty disables the panel.
GOOGLE_MAPS_KEY = os.environ.get("DW_GOOGLE_MAPS_KEY", "")

# Contact address in the User-Agent on every automated request. Required in
# production so the City can reach the operator.
CONTACT = os.environ.get("DW_CONTACT", "")


def user_agent() -> str:
    """Descriptive User-Agent. Never impersonate a browser."""
    suffix = f"; +{CONTACT}" if CONTACT else ""
    return f"DemolitionWatch/{__version__} (public-interest research{suffix})"
