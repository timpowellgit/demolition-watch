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
BRAMPTON_BASE = (
    "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/"
    "Planning_Land_Use_Development/FeatureServer"
)

BRAMPTON_FIELDS = {
    "number": "FILE_NUMBER",
    "address": "LOCATION",
    "status": "STATUS",
    "type": "APPLICATION_TYPE",
    "description": "PROPOSAL_DESCRIPTION",
    "description_fallback": "DESCRIPTION",
    "submitted": "DATE_RECEIVED",
    "ward": "WARD",
}

CITIES: dict[str, dict] = {
    "caledon": {
        "name": "Caledon",
        "licence": "Town of Caledon open data",
        "website": "https://www.caledon.ca/en/business-and-development/development-applications.aspx",
        "layers": [{
            "url": (
                "https://utility.arcgis.com/usrsvcs/servers/"
                "9ed3043721984296886c28f5ef4fb164/rest/services/AGOL/Dev_Apps_New/MapServer/0"
            ),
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
        }],
    },
    "oakville": {
        "name": "Oakville",
        "licence": "Town of Oakville open data",
        "website": "https://www.oakville.ca/business-development/planning-development/",
        "layers": [{
            "url": (
                "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/"
                "Planning_and_Development_Applications/FeatureServer/0"
            ),
            "fields": {
                "number": "FolderRSN",
                "address": "FolderName",
                "status": "Status",
                "type": "FolderType",
                "description": "Description",
                "submitted": "IntakeDate",
                "units": "Proposed_Total___of_Units",
            },
        }],
    },
    "brampton": {
        "name": "Brampton",
        "licence": "City of Brampton open data",
        "website": "https://www.brampton.ca/en/Business/planning-development/",
        "layers": [
            {"url": f"{BRAMPTON_BASE}/{layer}/query".replace("/query", ""), "fields": BRAMPTON_FIELDS}
            for layer in (5, 6, 7, 8, 9, 10, 11)
        ],
    },
    "mississauga": {
        "name": "Mississauga",
        "licence": "City of Mississauga open data",
        "website": "https://www.mississauga.ca/our-organization/data-and-maps/city-planning-data/",
        "layers": [{
            # The service name contains an en dash; keep it percent-encoded.
            "url": (
                "https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/"
                "Growth_Management_%E2%80%93_Active_Development_Applications/FeatureServer/0"
            ),
            "fields": {
                "number": "ApplicationNumber",
                "address": "SiteAddress",
                "status": "ApplicationStatus",
                "type": "ProposedUse",
                "description": "ApplicationDescription",
                "submitted": "SubmissionDate",
                "ward": "Ward",
            },
        }],
    },
    "kingston": {
        "name": "Kingston",
        "licence": "City of Kingston open data",
        "website": "https://www.cityofkingston.ca/business/planning-development/",
        "layers": [{
            "url": (
                "https://api.cityofkingston.ca/gis_unfed/rest/services/"
                "Planning/PlanningApplications_FGDB/MapServer/0"
            ),
            "address_split": True,
            "fields": {
                "number": "RECORD_ID",
                "address": "ADDR_FULL",
                "status": "RECORD_STATUS",
                "type": "RECORD_TYPE",
                "description": "DESCRIPTION",
                "url": "DASH_URL",
            },
        }],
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


def fetch_rows(city: str) -> list[tuple[dict, dict]]:
    """Every application record for *city*, paired with its layer mapping."""
    source = CITIES[city]
    collected: list[tuple[dict, dict]] = []
    for layer in source["layers"]:
        rows: list[dict] = []
        page = 2000
        while True:
            payload = http.get_json(_query_url(layer["url"], len(rows), page))
            batch = payload.get("features", [])
            rows.extend(batch)
            if len(batch) < page:
                break
            if len(rows) > 100_000:
                raise ValueError(f"{city} returned an implausible number of rows")
        collected.extend((feature, layer) for feature in rows)
    return collected


def feed_version(city: str) -> str | None:
    try:
        payload = http.get_json(f"{CITIES[city]['layers'][0]['url']}?f=json", attempts=1, timeout=30)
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


def normalise(city: str, feature: dict, layer: dict | None = None) -> dict | None:
    """Map one ArcGIS feature to the shared application shape."""
    source = CITIES[city]
    layer = layer or source["layers"][0]
    raw = feature.get("attributes") or feature
    # Some MapServer layers return fully qualified field names.
    attributes = {str(key).split(".")[-1]: value for key, value in raw.items()}
    fields = layer["fields"]

    number = _text(attributes.get(fields["number"]))
    address = _text(attributes.get(fields["address"]))
    if address and layer.get("address_split"):
        address = address.split(",")[0].strip()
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
        "description": _text(attributes.get(fields["description"]))
        or _text(attributes.get(fields.get("description_fallback", ""))),
        "submitted_at": _date(attributes.get(fields.get("submitted", ""))),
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
    records: dict[str, dict] = {}
    for feature, layer in fetch_rows(city):
        record = normalise(city, feature, layer)
        if record is not None and record["key"] not in records:
            records[record["key"]] = record
    return list(records.values())


def describe(city: str) -> str:
    return json.dumps(CITIES[city], indent=2)
