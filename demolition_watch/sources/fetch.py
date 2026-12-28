"""Download datasets into immutable, checksummed snapshots.

A snapshot is a gzipped CSV plus its SHA-256. Re-downloading identical content
produces an identical checksum, so nothing is duplicated. The files live under
data/snapshots/ and are never committed.
"""

from __future__ import annotations

import csv
import dataclasses
import datetime
import gzip
import hashlib
import io
import json
import os
import pathlib
import urllib.parse

from demolition_watch import config
from demolition_watch.sources import catalog, http


@dataclasses.dataclass(frozen=True)
class Snapshot:
    source: str
    url: str
    path: pathlib.Path
    sha256: str
    byte_size: int
    row_count: int
    retrieved_at: datetime.datetime
    source_version: str | None = None


def _log(message: str) -> None:
    print(f"[fetch] {message}", flush=True)


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _aic_rows() -> list[dict]:
    rows: list[dict] = []
    page = 2000
    while True:
        query = urllib.parse.urlencode(
            {
                "where": "1=1",
                "outFields": ",".join(catalog.AIC_FIELDS),
                "returnGeometry": "false",
                "resultOffset": len(rows),
                "resultRecordCount": page,
                "orderByFields": "FOLDERRSN",
                "f": "json",
            }
        )
        payload = http.get_json(f"{catalog.AIC_LAYER}?{query}")
        if "error" in payload or "features" not in payload:
            raise ValueError("AIC returned an invalid application page")
        batch = [feature["attributes"] for feature in payload["features"]]
        rows.extend(batch)
        _log(f"aic {len(rows)} rows (page {len(rows) // page})")
        if len(batch) < page:
            return rows


def _datastore_rows(resource_id: str) -> list[dict]:
    rows: list[dict] = []
    page = 32000
    while True:
        payload = http.get_json(
            http.ckan_url(
                "datastore_search",
                {"resource_id": resource_id, "limit": page, "offset": len(rows)},
            )
        )["result"]
        batch = payload["records"]
        rows.extend(batch)
        _log(f"datastore {resource_id[:8]} {len(rows)} rows")
        if len(batch) < page:
            return rows


def _filtered_rows(resource_id: str, filters: dict, fields: tuple[str, ...]) -> list[dict]:
    rows: list[dict] = []
    page = 32000
    while True:
        payload = http.get_json(
            http.ckan_url(
                "datastore_search",
                {
                    "resource_id": resource_id,
                    "filters": json.dumps(filters),
                    "limit": page,
                    "offset": len(rows),
                },
            )
        )["result"]
        batch = payload["records"]
        rows.extend({field: record.get(field) for field in fields} for record in batch)
        _log(f"filtered {resource_id[:8]} {len(rows)} rows")
        if len(batch) < page:
            return rows


def _ckan_version(package: str) -> str | None:
    result = http.get_json(
        http.ckan_url("package_show", {"id": package}), attempts=1, timeout=30
    )
    data = result.get("result") or {}
    value = data.get("last_refreshed") or data.get("metadata_modified")
    return str(value) if value else None


def feed_version(source: str) -> str | None:
    """Ask the City when this dataset last changed. None means "unknown"."""
    try:
        if source == "aic_applications":
            meta = catalog.AIC_LAYER.split("/query")[0] + "?f=json"
            data = http.get_json(meta, attempts=2, timeout=30)
            info = data.get("editingInfo") or {}
            value = info.get("lastEditDate") or data.get("lastEditDate")
            return str(value) if value else None
        if source == "multi_unit_permits":
            parts = [_ckan_version(name) for name in catalog.PERMIT_PACKAGES]
            return "|".join(part or "" for part in parts) if any(parts) else None
        package = catalog.PACKAGE_SLUGS.get(source)
        return _ckan_version(package) if package else None
    except (OSError, RuntimeError, ValueError, KeyError):
        return None


def collect_rows(source: str) -> list[dict]:
    """Download every row for *source*. Read-only public endpoints only."""
    if source == "aic_applications":
        return _aic_rows()
    if source == "multi_unit_permits":
        rows: list[dict] = []
        for resource_id in catalog.PERMIT_RESOURCES.values():
            for structure_type in catalog.PERMIT_STRUCTURE_TYPES:
                rows.extend(
                    _filtered_rows(
                        resource_id,
                        {"STRUCTURE_TYPE": structure_type},
                        catalog.PERMIT_FIELDS,
                    )
                )
        return rows
    try:
        resource_id = catalog.CKAN_RESOURCES[source]
    except KeyError as error:
        raise KeyError(f"unknown source {source!r}") from error
    return _datastore_rows(resource_id)


def _csv_bytes(fieldnames: list[str], rows: list[dict]) -> bytes:
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    # mtime=0 keeps the gzip header stable, so identical data gives an
    # identical checksum.
    return gzip.compress(text.getvalue().encode("utf-8"), mtime=0)


def _existing_copy(source: str, sha: str, size: int) -> pathlib.Path | None:
    """A file anywhere for this source with the same checksum, if one exists."""
    root = config.SNAPSHOT_DIR / source
    if not root.is_dir():
        return None
    for candidate in root.glob(f"*/*-{sha[:8]}.csv.gz"):
        try:
            if candidate.stat().st_size == size:
                return candidate
        except OSError:
            continue
    return None


def write_snapshot(
    source: str, rows: list[dict], url: str, *, version: str | None = None
) -> Snapshot:
    retrieved_at = _utcnow()
    directory = config.SNAPSHOT_DIR / source / retrieved_at.strftime("%Y-%m-%d")
    directory.mkdir(parents=True, exist_ok=True)

    fieldnames: list[str] = []
    for row in rows:
        for field in row:
            if field not in fieldnames:
                fieldnames.append(field)

    body = _csv_bytes(fieldnames, rows)
    sha = hashlib.sha256(body).hexdigest()
    path = directory / f"{retrieved_at.strftime('%Y%m%dT%H%M%SZ')}-{sha[:8]}.csv.gz"

    # Identical content on a later day is hard-linked to the earlier file, so a
    # feed that has not changed costs no extra disk.
    existing = _existing_copy(source, sha, len(body))
    if existing is not None and existing != path:
        if path.exists():
            path.unlink()
        os.link(existing, path)
    else:
        path.write_bytes(body)
    return Snapshot(
        source=source,
        url=url,
        path=path,
        sha256=sha,
        byte_size=len(body),
        row_count=len(rows),
        retrieved_at=retrieved_at,
        source_version=version,
    )


def read_snapshot(snapshot: Snapshot) -> list[dict]:
    with gzip.open(snapshot.path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def latest_local_snapshot(
    source: str, on_date: datetime.date | None = None
) -> Snapshot | None:
    """Most recent snapshot taken today (UTC), if one exists."""
    day = (on_date or _utcnow().date()).isoformat()
    directory = config.SNAPSHOT_DIR / source / day
    if not directory.is_dir():
        return None
    files = sorted(directory.glob("*.csv.gz"))
    if not files:
        return None
    path = files[-1]
    body = path.read_bytes()
    return Snapshot(
        source=source,
        url=catalog.DATASETS[source].url,
        path=path,
        sha256=hashlib.sha256(body).hexdigest(),
        byte_size=len(body),
        row_count=_count_rows(path),
        retrieved_at=datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.UTC),
    )


def _count_rows(path: pathlib.Path) -> int:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def acquire(source: str, refresh: bool, version: str | None = None) -> Snapshot:
    """Fetch *source*, unless a snapshot from today can be reused."""
    if not refresh:
        existing = latest_local_snapshot(source)
        if existing is not None:
            return dataclasses.replace(existing, source_version=version)
    rows = collect_rows(source)
    return write_snapshot(source, rows, catalog.DATASETS[source].url, version=version)
