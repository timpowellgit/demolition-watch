"""Database connection and migration runner."""

from __future__ import annotations

import pathlib

import psycopg

from demolition_watch import config

MIGRATIONS = pathlib.Path(__file__).resolve().parent / "migrations"


class ConfigurationError(RuntimeError):
    """Raised when a required credential is absent. Never falls back."""


def _bounded(url: str) -> str:
    """Add a connect timeout, and give libpq a CA bundle on Neon.

    Neon's DSN requires verify-full together with channel binding, and libpq
    looks for ~/.postgresql/root.crt rather than the system store. Pointing
    sslrootcert at "system" keeps verification intact on CI runners instead of
    downgrading to a weaker mode (which channel binding refuses anyway).
    """
    if not url:
        return url
    additions = []
    if "connect_timeout=" not in url:
        additions.append("connect_timeout=15")
    if ".neon.tech" in url and "sslmode=verify-full" in url and "sslrootcert=" not in url:
        # libpq's "system" value is not supported by every build; the Debian
        # and Ubuntu bundle lives at a fixed path.
        additions.append("sslrootcert=/etc/ssl/certs/ca-certificates.crt")
    if not additions:
        return url
    separator = "&" if "?" in url else "?"
    return url + separator + "&".join(additions)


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
