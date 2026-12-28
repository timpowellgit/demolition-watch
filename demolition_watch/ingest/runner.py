"""Run one ingestion pass per source, recording success and failure."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import traceback

import psycopg

from demolition_watch import db
from demolition_watch.ingest import loaders
from demolition_watch.sources import catalog, fetch, municipalities

# Compatibility with the initial, pre-fingerprint imports and the verified
# public-only seed (zero ingestion errors). Any loader/schema edit invalidates it.
INITIAL_LOADER_FINGERPRINT = 'ac638620d7c0a7c0283a13adb1d481d6c5b280caa8d54abf8f16979047363c8c'


def loader_fingerprint() -> str:
    root = pathlib.Path(__file__).resolve().parent.parent
    paths = [root / name for name in ('addresses.py', 'ingest/loaders.py',
             'ingest/store.py', 'ingest/events.py')] + sorted((root / 'migrations').glob('*.sql'))
    digest = hashlib.sha256()
    for path in paths:
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def reusable_import(conn: psycopg.Connection, source: str, snapshot_id: int,
                    fingerprint: str) -> bool:
    """Reuse only the latest completed, error-free import of these exact bytes."""
    with conn.cursor() as cursor:
        cursor.execute(
            "select r.status, r.snapshot_id, r.detail, "
            "exists(select 1 from ingestion_error e where e.run_id=r.id), "
            "(select max(id) from source_snapshot where source=%s) "
            "from ingestion_run r where r.source=%s and r.finished_at is not null "
            "order by r.id desc limit 1", (source, source))
        row = cursor.fetchone()
    if not row or row[0] != 'succeeded' or row[1] != snapshot_id or row[3] or row[4] != snapshot_id:
        return False
    if row[2] is None:
        return fingerprint == INITIAL_LOADER_FINGERPRINT
    try:
        return json.loads(row[2]).get('loader_fingerprint') == fingerprint
    except (ValueError, AttributeError):
        return False


@dataclasses.dataclass
class SourceResult:
    source: str
    status: str
    rows_read: int = 0
    rows_written: int = 0
    snapshot_path: str | None = None
    detail: str | None = None


def _start_run(conn: psycopg.Connection, source: str, url: str) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "insert into ingestion_run (source, source_url) values (%s, %s) returning id",
            (source, url),
        )
        run_id = cursor.fetchone()[0]
    conn.commit()
    return run_id


def _finish_run(
    conn: psycopg.Connection,
    run_id: int,
    *,
    status: str,
    rows_read: int = 0,
    rows_written: int = 0,
    snapshot_id: int | None = None,
    detail: str | None = None,
) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            "update ingestion_run set status = %s, finished_at = now(), "
            "rows_read = %s, rows_written = %s, snapshot_id = %s, detail = %s "
            "where id = %s",
            (status, rows_read, rows_written, snapshot_id, detail, run_id),
        )
    conn.commit()


def _record_snapshot(conn: psycopg.Connection, snapshot: fetch.Snapshot) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "insert into source_snapshot "
            "(source, retrieved_at, url, sha256, byte_size, row_count, path) "
            "values (%s, %s, %s, %s, %s, %s, %s) "
            "on conflict (source, sha256) do nothing "
            "returning id",
            (
                snapshot.source,
                snapshot.retrieved_at,
                snapshot.url,
                snapshot.sha256,
                snapshot.byte_size,
                snapshot.row_count,
                str(snapshot.path),
            ),
        )
        row = cursor.fetchone()
        if row is not None:
            return row[0]
        cursor.execute(
            "select id from source_snapshot where source = %s and sha256 = %s",
            (snapshot.source, snapshot.sha256),
        )
        return cursor.fetchone()[0]


def _last_loaded_version(conn: psycopg.Connection, source: str) -> str | None:
    with conn.cursor() as cursor:
        cursor.execute("select version from source_version where source = %s", (source,))
        row = cursor.fetchone()
    return row[0] if row else None


def _remember_version(conn: psycopg.Connection, source: str, version: str | None) -> None:
    if not version:
        return
    with conn.cursor() as cursor:
        cursor.execute(
            "insert into source_version (source, version) values (%s, %s) "
            "on conflict (source) do update set version = excluded.version, checked_at = now()",
            (source, version),
        )


def run_source(conn: psycopg.Connection, source: str, *, refresh: bool,
               reuse_unchanged: bool = False,
               version: str | None = None) -> SourceResult:
    run_id = _start_run(conn, source, catalog.DATASETS[source].url)
    try:
        snapshot = fetch.acquire(source, refresh, version)
        rows = fetch.read_snapshot(snapshot)
        if not rows:
            raise ValueError(f"Unexpected empty feed: {source}")
        snapshot_id = _record_snapshot(conn, snapshot)
        fingerprint = loader_fingerprint()
        reused = reuse_unchanged and reusable_import(conn, source, snapshot_id, fingerprint)
        written = 0 if reused else loaders.LOADERS[source](conn, rows, run_id)
        # Commit data, version and success marker together in _finish_run.
        _remember_version(conn, source, version)
        _finish_run(
            conn,
            run_id,
            status="succeeded",
            rows_read=len(rows),
            rows_written=written,
            snapshot_id=snapshot_id,
            detail=json.dumps({'loader_fingerprint': fingerprint, 'reused_unchanged': reused}),
        )
        return SourceResult(
            source=source,
            status="succeeded",
            rows_read=len(rows),
            rows_written=written,
            snapshot_path=str(snapshot.path),
        )
    except Exception:
        conn.rollback()
        detail = traceback.format_exc()
        _finish_run(conn, run_id, status="failed", detail=detail)
        return SourceResult(source=source, status="failed", detail=detail)


def run(
    sources: list[str] | None = None,
    *,
    refresh: bool = False,
    reuse_unchanged: bool = False,
    force: bool = False,
) -> list[SourceResult]:
    conn = db.connect("app")
    try:
        results = []
        for source in sources or list(catalog.DATASET_ORDER):
            version = None if force else fetch.feed_version(source)
            if version and _last_loaded_version(conn, source) == version:
                run_id = _start_run(conn, source, catalog.DATASETS[source].url)
                _finish_run(conn, run_id, status="skipped",
                            detail=f"unchanged ({version})")
                result = SourceResult(source=source, status="skipped", detail=version)
                results.append(result)
                print(f"{'skipped':<9} {source:<28} unchanged")
                continue
            result = run_source(conn, source, refresh=refresh,
                                reuse_unchanged=reuse_unchanged, version=version)
            results.append(result)
            summary = (
                f"{result.status:<9} {source:<28} "
                f"read={result.rows_read:<7} written={result.rows_written}"
            )
            print(summary)
            if result.status == "failed":
                print(result.detail)
        return results
    finally:
        conn.close()


def run_city(city: str) -> SourceResult:
    """Ingest one municipality's development-application feed."""
    if city not in municipalities.CITIES:
        raise KeyError(f"unknown city {city!r}")
    conn = db.connect("app")
    source = f"city:{city}"
    run_id = _start_run(conn, source, municipalities.CITIES[city]["layers"][0]["url"])
    try:
        rows = municipalities.collect(city)
        written = loaders.load_municipal_applications(conn, rows, run_id)
        conn.commit()
        _finish_run(conn, run_id, status="succeeded", rows_read=len(rows), rows_written=written)
        print(f"{'succeeded':<9} {source:<28} read={len(rows):<7} written={written}")
        return SourceResult(source=source, status="succeeded", rows_read=len(rows), rows_written=written)
    except Exception:
        conn.rollback()
        detail = traceback.format_exc()
        _finish_run(conn, run_id, status="failed", detail=detail)
        print(f"{'failed':<9} {source:<28}")
        print(detail)
        return SourceResult(source=source, status="failed", detail=detail)
    finally:
        conn.close()
