"""Refuse to run production on development defaults.

Called at startup by `serve` and by the `check` command. Returns a list of
problems rather than raising, so the operator sees all of them at once.
"""

from __future__ import annotations

import re
import urllib.parse

from demolition_watch import config

DEV_SECRETS = {
    "",
    "dev-only-insecure-secret",
    "change-me",
    "changeme",
}

MIN_SECRET_LENGTH = 32


def problems() -> list[str]:
    """Return every configuration problem, or an empty list."""
    issues: list[str] = []

    if config.ENVIRONMENT not in ("development", "production"):
        issues.append(
            f"DW_ENVIRONMENT must be 'development' or 'production', not {config.ENVIRONMENT!r}"
        )
    if config.ENVIRONMENT != "production":
        return issues

    parsed = urllib.parse.urlparse(config.SITE_URL)
    if parsed.scheme != "https" or not parsed.netloc:
        issues.append(f"SITE_URL must be an https URL, not {config.SITE_URL!r}")

    if config.SECRET_KEY in DEV_SECRETS or len(config.SECRET_KEY) < MIN_SECRET_LENGTH:
        issues.append("DW_SECRET_KEY is missing, a known default, or shorter than 32 characters")

    if not config.APP_DATABASE_URL:
        issues.append("APP_DATABASE_URL is required; the app never falls back to owner credentials")
    elif config.APP_DATABASE_URL == config.DATABASE_URL:
        issues.append("APP_DATABASE_URL must use the runtime role, not the schema owner")

    if not config.ADMIN_PASSWORD_HASH:
        issues.append("DW_ADMIN_PASSWORD_HASH is required in production")
    elif config.ADMIN_PASSWORD:
        issues.append("DW_ADMIN_PASSWORD (plaintext) must not be set in production")
    if re.search(r"password|changeme", config.ADMIN_PASSWORD_HASH or "", re.IGNORECASE):
        issues.append("DW_ADMIN_PASSWORD_HASH looks like a placeholder")

    if config.ADMIN_EMAIL.endswith("@localhost") or not config.ADMIN_EMAIL:
        issues.append("DW_ADMIN_EMAIL must be a real address")

    if not config.CONTACT:
        issues.append("DW_CONTACT is required so automated requests are identifiable")

    if config.EMAIL_ENABLED:
        if not config.SMTP_HOST:
            issues.append("DW_EMAIL_ENABLED=1 requires DW_SMTP_HOST")
        if "localhost" in config.MAIL_FROM:
            issues.append("DW_MAIL_FROM must be a real sender address when email is enabled")

    return issues


def describe() -> str:
    lines = [
        f"environment:      {config.ENVIRONMENT}",
        f"preview:          {'yes' if config.PREVIEW else 'no'}",
        f"email:            {'enabled' if config.EMAIL_ENABLED else 'disabled'}",
        f"public URL:       {config.SITE_URL}",
        f"runtime role:     {'set' if config.APP_DATABASE_URL else 'MISSING'}",
        f"operator:         {config.ADMIN_EMAIL}",
    ]
    return "\n".join(lines)
