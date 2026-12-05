"""Run one ingestion pass per source, recording success and failure."""

from __future__ import annotations

import dataclasses
import traceback

import psycopg

from demolition_watch import db
from demolition_watch.ingest import loaders
from demolition_watch.sources import catalog, fetch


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


def run_source(conn: psycopg.Connection, source: str, *, refresh: bool) -> SourceResult:
    run_id = _start_run(conn, source, catalog.DATASETS[source].url)
    try:
        snapshot = fetch.acquire(source, refresh)
        rows = fetch.read_snapshot(snapshot)
        snapshot_id = _record_snapshot(conn, snapshot)
        written = loaders.LOADERS[source](conn, rows, run_id)
        conn.commit()
        _finish_run(
            conn,
            run_id,
            status="succeeded",
            rows_read=len(rows),
            rows_written=written,
            snapshot_id=snapshot_id,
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
    migrate: bool = True,
) -> list[SourceResult]:
    if migrate:
        owner = db.connect("owner")
        try:
            db.migrate(owner)
        finally:
            owner.close()
    conn = db.connect("app")
    try:
        results = []
        for source in sources or list(catalog.DATASET_ORDER):
            result = run_source(conn, source, refresh=refresh)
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
