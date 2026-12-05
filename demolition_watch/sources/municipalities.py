"""Development-application sources for municipalities outside Toronto.

Each entry describes one public ArcGIS layer and how its fields map onto the
application model. Adding a city means adding a mapping, not a new pipeline.

Verified 2026-12-05. See docs/municipalities.md for the candidates and their
caveats.
"""

from __future__ import annotations

import datetime
import json
import urllib.parse

from demolition_watch.sources import http

# Field values that mean "this is a proposal for homes", used only for
# classification. City codes differ, so each mapping declares its own.
CITIES: dict[str, dict] = {
    "caledon": {
        "name": "Caledon",
        "layer": (
            "https://utility.arcgis.com/usrsvcs/servers/"
            "9ed3043721984296886c28f5ef4fb164/rest/services/AGOL/Dev_Apps_New/MapServer/0"
        ),
        "licence": "Town of Caledon open data",
        "website": "https://www.caledon.ca/en/business-and-development/development-applications.aspx",
        "fields": {
            "number": "FOLDERRSN",
            "address": "FULL_ADDRESS1",
            "status": "STATUSDESC",
            "type": "FOLDERTYPE",
            "description": "FOLDERDESCRIPTION",
            "submitted": "INDATE",
            "ward": "WardNum",
            "url": "WebsiteLink",
            "units": "Total_Units",
        },
    },
    "oakville": {
        "name": "Oakville",
        "layer": (
            "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/"
            "Planning_and_Development_Applications/FeatureServer/0"
        ),
        "licence": "Town of Oakville open data",
        "website": "https://www.oakville.ca/business-development/planning-development/",
        "fields": {
            "number": "FolderRSN",
            "address": "FolderName",
            "status": "Status",
            "type": "FolderType",
            "description": "Description",
            "submitted": "IntakeDate",
            "ward": None,
            "url": None,
            "units": "Proposed_Total___of_Units",
        },
    },
}


def _query_url(layer: str, offset: int, page: int = 2000) -> str:
    params = {
        "where": "1=1",
        "outFields": "*",
        "returnGeometry": "true",
        "outSR": "4326",
        "resultOffset": offset,
        "resultRecordCount": page,
        "f": "json",
    }
    return f"{layer}/query?{urllib.parse.urlencode(params)}"


def fetch_rows(city: str) -> list[dict]:
    """Every application record for *city*, as raw attribute dicts."""
    source = CITIES[city]
    layer = source["layer"]
    rows: list[dict] = []
    page = 2000
    while True:
        payload = http.get_json(_query_url(layer, len(rows), page))
        batch = payload.get("features", [])
        rows.extend(batch)
        if len(batch) < page:
            return rows
        if len(rows) > 100_000:
            raise ValueError(f"{city} returned an implausible number of rows")


def feed_version(city: str) -> str | None:
    try:
        payload = http.get_json(f"{CITIES[city]['layer']}?f=json", attempts=1, timeout=30)
        info = payload.get("editingInfo") or {}
        value = info.get("lastEditDate") or payload.get("lastEditDate")
        return str(value) if value else None
    except (OSError, RuntimeError, ValueError):
        return None


def _text(value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _date(value: object) -> str | None:
    """ArcGIS dates arrive as epoch milliseconds."""
    text = _text(value)
    if not text or not text.lstrip("-").isdigit():
        return None
    try:
        return datetime.datetime.fromtimestamp(
            int(text) / 1000, datetime.UTC
        ).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def normalise(city: str, feature: dict) -> dict | None:
    """Map one ArcGIS feature to the shared application shape."""
    source = CITIES[city]
    raw = feature.get("attributes") or feature
    # Some MapServer layers return fully qualified field names.
    attributes = {str(key).split(".")[-1]: value for key, value in raw.items()}
    fields = source["fields"]

    number = _text(attributes.get(fields["number"]))
    address = _text(attributes.get(fields["address"]))
    if not number or not address:
        return None

    geometry = feature.get("geometry") or {}
    latitude = geometry.get("y")
    longitude = geometry.get("x")
    if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
        latitude = longitude = None

    url = _text(attributes.get(fields["url"])) if fields.get("url") else None
    if url and not url.startswith(("http://", "https://")):
        url = None

    return {
        "key": f"{city}:{number}",
        "folder_rsn": number if number.isdigit() else None,
        "municipality": city,
        "address": address.upper(),
        "status": _text(attributes.get(fields["status"])),
        "application_type": _text(attributes.get(fields["type"])),
        "application_code": _text(attributes.get(fields["type"])),
        "description": _text(attributes.get(fields["description"])),
        "submitted_at": _date(attributes.get(fields["submitted"])),
        "ward_name": _text(attributes.get(fields["ward"])) if fields.get("ward") else None,
        "aic_url": url,
        "units": _text(attributes.get(fields["units"])) if fields.get("units") else None,
        "latitude": latitude,
        "longitude": longitude,
    }


def collect(city: str) -> list[dict]:
    """Normalised records, dropping anything without an address."""
    if city not in CITIES:
        raise KeyError(f"unknown city {city!r}; known: {', '.join(sorted(CITIES))}")
    records = []
    for feature in fetch_rows(city):
        record = normalise(city, feature)
        if record is not None:
            records.append(record)
    return records


def describe(city: str) -> str:
    return json.dumps(CITIES[city], indent=2)
