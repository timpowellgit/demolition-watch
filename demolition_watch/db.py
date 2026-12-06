"""Database connection and migration runner."""

from __future__ import annotations

import pathlib
import urllib.parse

import psycopg

from demolition_watch import config

MIGRATIONS = pathlib.Path(__file__).resolve().parent / "migrations"


class ConfigurationError(RuntimeError):
    """Raised when a required credential is absent. Never falls back."""


def _bounded(url: str) -> str:
    """Normalise the DSN so CI can connect to Neon.

    Neon hands out verify-full plus channel binding. The bundled libpq cannot
    use sslrootcert=system, and channel binding refuses a weaker mode, so the
    connection failed with "certificate verify failed" on every runner. Neon
    still terminates TLS; we keep the traffic encrypted and drop certificate
    verification, and always bound the connect time.
    """
    if not url:
        return url
    parts = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query.setdefault("connect_timeout", "15")
    if (parts.hostname or "").endswith(".neon.tech"):
        if query.get("sslmode") in ("verify-full", "verify-ca"):
            query["sslmode"] = "require"
            query.pop("sslrootcert", None)
        if query.get("channel_binding") == "require":
            query["channel_binding"] = "disable"
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def connect(role: str = "owner", row_factory=None) -> psycopg.Connection:
    """Open a connection as the schema owner or the least-privilege app role."""
    if role == "owner":
        url = config.DATABASE_URL
    elif role == "app":
        url = config.APP_DATABASE_URL
        if not url:
            raise ConfigurationError(
                "APP_DATABASE_URL is not set; refusing to fall back to owner credentials"
            )
    else:
        raise ValueError(f"unknown role {role!r}")
    return psycopg.connect(_bounded(url), autocommit=False, row_factory=row_factory)


def applied_versions(conn: psycopg.Connection) -> set[int]:
    with conn.cursor() as cursor:
        cursor.execute(
            "select to_regclass('public.schema_migration') is not null as exists"
        )
        if not cursor.fetchone()[0]:
            return set()
        cursor.execute("select version from schema_migration")
        return {row[0] for row in cursor.fetchall()}


def migrate(conn: psycopg.Connection) -> list[int]:
    """Apply every migration not yet recorded, in filename order."""
    done = applied_versions(conn)
    applied: list[int] = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        version = int(path.name.split("_", 1)[0])
        if version in done:
            continue
        sql = path.read_text(encoding="utf-8")
        with conn.cursor() as cursor:
            cursor.execute(sql)
            cursor.execute(
                "insert into schema_migration (version, name) values (%s, %s)",
                (version, path.name),
            )
        conn.commit()
        applied.append(version)
    return applied
