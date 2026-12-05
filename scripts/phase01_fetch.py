#!/usr/bin/env python3
"""Download the public datasets used by the Phase 0.1 detection study.

Everything lands in data/cache/ (git-ignored) so the analysis in
phase01_detection.py is reproducible without hitting the network again.

Usage:
    python3 scripts/phase01_fetch.py            # use cache when present
    python3 scripts/phase01_fetch.py --refresh  # force re-download
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import time
import urllib.parse
import urllib.request

CKAN = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"
CACHE = pathlib.Path(__file__).resolve().parent.parent / "data" / "cache"

# datastore resource ids (verified against package_show on 2026-12-04)
RESOURCES = {
    "rental_demolition": "3ad8e86d-f166-4279-85e8-69b752248c16",
    "development_applications": "8907d8ed-c515-4ce9-b674-9f8c6eefcf0d",
    "rentsafe_registration": "3ad76a8c-0518-4df2-b94e-8c747d62f8c1",
    "subsidized_housing": "449a5cf0-af7d-43cc-bff9-4330008f1bd4",
}

# building permit resources: apartment / multiple-unit records only
PERMIT_RESOURCES = {
    "active": "6d0229af-bc54-46de-9c2b-26759b01dd05",
    "cleared": "a96c0ba4-3026-402b-b09d-5b1268b8f810",
}
PERMIT_STRUCTURE_TYPES = ("Apartment Building", "Multiple Unit Building")
PERMIT_FIELDS = (
    "STREET_NUM",
    "STREET_NAME",
    "STREET_TYPE",
    "STREET_DIRECTION",
    "APPLICATION_DATE",
    "ISSUED_DATE",
    "DWELLING_UNITS_LOST",
    "DWELLING_UNITS_CREATED",
    "CURRENT_USE",
    "STRUCTURE_TYPE",
    "DESCRIPTION",
    "WORK",
    "STATUS",
)

AIC_LAYER = (
    "https://services3.arcgis.com/b9WvedVPoizGfvfD/ArcGIS/rest/services/"
    "COTGEO_IBMS_AIC_POINT/FeatureServer/0/query"
)
AIC_FIELDS = (
    "FOLDERRSN",
    "PROPERTYRSN",
    "FULL_ADDRESS",
    "FOLDERTYPE_DESC",
    "STATUS_DESC",
    "SUBMIT_DATE",
    "FOLDERDESCRIPTION",
    "AIC_URL",
    "APPLICATION_TYPE",
    "APPLICATION_NUMBER",
    "WARD_NAME",
    "LATITUDE",
    "LONGITUDE",
    "LAST_MODIFIED_DATE",
)


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=300) as response:
        return json.load(response)


def _get_bytes_with_retry(url: str, attempts: int = 4) -> bytes:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=300) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (404, 429, 500, 502, 503, 504):
                raise
        except urllib.error.URLError as error:
            last_error = error
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed to download {url}") from last_error


def _get_json_with_retry(url: str, attempts: int = 4) -> dict:
    return json.loads(_get_bytes_with_retry(url, attempts))


def download_datastore(resource_id: str, destination: pathlib.Path) -> None:
    """Page through datastore_search instead of the flaky dump endpoint."""
    rows: list[dict] = []
    fields: list[str] | None = None
    offset = 0
    while True:
        query = urllib.parse.urlencode(
            {"resource_id": resource_id, "limit": 32000, "offset": offset}
        )
        result = _get_json_with_retry(f"{CKAN}/datastore_search?{query}")["result"]
        if fields is None:
            fields = [field["id"] for field in result["fields"]]
        batch = result["records"]
        rows.extend(batch)
        if len(batch) < 32000:
            break
        offset += 32000
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields or [], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def fetch_filtered(resource_id: str, filters: dict, fields: tuple[str, ...]) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        query = urllib.parse.urlencode(
            {
                "resource_id": resource_id,
                "filters": json.dumps(filters),
                "limit": 32000,
                "offset": offset,
            }
        )
        result = _get_json(f"{CKAN}/datastore_search?{query}")["result"]
        batch = result["records"]
        for record in batch:
            rows.append({field: record.get(field) for field in fields})
        if len(batch) < 32000:
            return rows
        offset += 32000


def fetch_aic_layer() -> list[dict]:
    rows: list[dict] = []
    offset = 0
    page = 2000
    while True:
        query = urllib.parse.urlencode(
            {
                "where": "1=1",
                "outFields": ",".join(AIC_FIELDS),
                "returnGeometry": "false",
                "resultOffset": offset,
                "resultRecordCount": page,
                "orderByFields": "FOLDERRSN",
                "f": "json",
            }
        )
        result = _get_json(f"{AIC_LAYER}?{query}")
        batch = [feature["attributes"] for feature in result.get("features", [])]
        rows.extend(batch)
        if len(batch) < page:
            return rows
        offset += page


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)

    for name, resource_id in RESOURCES.items():
        destination = CACHE / f"{name}.csv"
        if destination.exists() and not args.refresh:
            print(f"cached  {destination.name}")
            continue
        print(f"fetch   {destination.name}")
        download_datastore(resource_id, destination)

    permits_path = CACHE / "permits_multiunit.csv"
    if permits_path.exists() and not args.refresh:
        print(f"cached  {permits_path.name}")
    else:
        rows: list[dict] = []
        for label, resource_id in PERMIT_RESOURCES.items():
            for structure_type in PERMIT_STRUCTURE_TYPES:
                print(f"fetch   {permits_path.name} <{label}/{structure_type}>")
                rows.extend(fetch_filtered(resource_id, {"STRUCTURE_TYPE": structure_type}, PERMIT_FIELDS))
        with permits_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=PERMIT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"wrote   {permits_path.name} ({len(rows)} rows)")

    aic_path = CACHE / "aic_layer.csv"
    if aic_path.exists() and not args.refresh:
        print(f"cached  {aic_path.name}")
        return
    print(f"fetch   {aic_path.name}")
    aic_rows = fetch_aic_layer()
    with aic_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=AIC_FIELDS)
        writer.writeheader()
        writer.writerows(aic_rows)
    print(f"wrote   {aic_path.name} ({len(aic_rows)} rows)")


if __name__ == "__main__":
    main()
