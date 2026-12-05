"""Publish a narrow snapshot of recent active City demolition permit records."""

from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import itertools
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import urlencode
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from demolition_watch import config
from demolition_watch.ingest.store import clean, to_date
from demolition_watch.sources import catalog, http

PERMIT_SOURCE = "https://open.toronto.ca/dataset/building-permits-active-permits/"
ADDRESS_SOURCE = "https://open.toronto.ca/dataset/address-points-municipal-toronto-one-address-repository/"
ADDRESS_RESOURCE = "0b3756af-9caf-4f0f-ac28-9c6617adede4"
PERMIT_LOOKUP = (
    "https://www.toronto.ca/services-payments/building-construction/building-permit/"
    "after-you-apply-for-a-building-permit/search-the-status-of-a-building-permit-application/"
)
HISTORY_DAYS = 90
PERMIT_FIELDS = (
    "PERMIT_NUM", "REVISION_NUM", "PERMIT_TYPE", "WORK", "STREET_NUM", "STREET_NAME",
    "STREET_TYPE", "STREET_DIRECTION", "GEO_ID", "APPLICATION_DATE", "ISSUED_DATE",
    "STATUS", "DESCRIPTION", "CURRENT_USE", "PROPOSED_USE", "STRUCTURE_TYPE", "BUILDER_NAME",
)
IDENTIFIER = re.compile(r"[0-9A-Z][0-9A-Z /-]{1,39}", re.I)
COMPANY = re.compile(
    r"[\w&’'()., /-]+\b(?:Inc|Ltd|Limited|Corp|Corporation|ULC|LLC|LLP|Ltée)\.?$", re.I
)
MATERIALS = re.compile(r"\b(brick(?:work|s)?|masonry)\b", re.I)
CONTACT = re.compile(r"@|https?://|\b\d{3}[ -]?\d{3}[ -]?\d{4}\b", re.I)
PURPOSE = (
    (r"\bsubway extension\b", "Transit construction"),
    (r"\b(?:to|for)\s+(?:construct(?:ion of)?|build(?:ing)?|erect)\b", "New construction"),
    (r"\b(?:in preparation for|to facilitate|to allow(?: for)?)\s+(?:the\s+)?redevelopment\b", "Redevelopment"),
)
TORONTO = ZoneInfo("America/Toronto")


def datastore(resource: str, **params: object) -> dict:
    url = http.ckan_url("datastore_search", {"resource_id": resource, **params})
    result = http.get_json(url, attempts=2, timeout=40)
    if not result.get("success") or not isinstance(result.get("result", {}).get("records"), list):
        raise ValueError("Toronto Open Data returned an invalid demolition tracker response")
    return result["result"]


def download_permits() -> list[dict]:
    """Include dedicated demolition folders and demolition work in other permits."""
    rows = {}
    resource = catalog.PERMIT_RESOURCES["active"]
    for field in ("WORK", "PERMIT_TYPE"):
        offset = 0
        while True:
            result = datastore(resource, q=json.dumps({field: "Demolition"}), limit=1000,
                               sort="_id asc", offset=offset, fields=",".join(("_id", *PERMIT_FIELDS)))
            batch = result["records"]
            rows.update((row["_id"], row) for row in batch)
            offset += len(batch)
            if offset >= result["total"]:
                break
            if not batch:
                raise ValueError("Toronto demolition permit pagination stopped early")
    return list(rows.values())


def permit_address(row: dict) -> str:
    return " ".join(value for field in ("STREET_NUM", "STREET_NAME", "STREET_TYPE", "STREET_DIRECTION")
                    if (value := clean(row.get(field))))


def search_map_url(address: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": f"{address}, Toronto"})


def street_view_url(latitude: float, longitude: float) -> str:
    return "https://www.google.com/maps/@?" + urlencode({
        "api": 1, "map_action": "pano", "viewpoint": f"{latitude:.6f},{longitude:.6f}",
    })


def location_key(address: str) -> str:
    return " ".join(re.findall(r"[\w]+", address.casefold()))


def download_points(ids: set[int]) -> dict[int, dict]:
    points = {}
    for batch in itertools.batched(sorted(ids), 100):
        result = datastore(ADDRESS_RESOURCE, filters=json.dumps({"ADDRESS_POINT_ID": batch}),
                           fields="ADDRESS_POINT_ID,ADDRESS_FULL,WARD_NAME,geometry", limit=1000)
        if len(result["records"]) != result["total"]:
            raise ValueError("Toronto address point lookup was incomplete")
        for row in result["records"]:
            points[row["ADDRESS_POINT_ID"]] = row
    return points


def coordinates(point: dict, address: str) -> tuple[float, float] | None:
    if location_key(point.get("ADDRESS_FULL") or "") != location_key(address):
        return None
    try:
        geometry = json.loads(point.get("geometry") or "null")
        if not geometry or geometry["type"] != "Point":
            return None
        longitude, latitude = (float(value) for value in geometry["coordinates"][:2])
    except (ValueError, TypeError, KeyError):
        return None
    if 43.5 <= latitude <= 44 and -80 <= longitude <= -79:
        return round(latitude, 6), round(longitude, 6)
    return None


def revision(row: dict) -> tuple[int, int]:
    number = str(row.get("REVISION_NUM") or "")
    return (int(number) if number.isdecimal() else -1, int(row.get("_id") or 0))


def recent_permits(rows: list[dict], today: dt.date) -> list[tuple[dict, str, dt.date]]:
    latest = {}
    for row in rows:
        number = clean(row.get("PERMIT_NUM"))
        address = permit_address(row)
        work = str(row.get("WORK") or "").strip().casefold()
        permit_type = str(row.get("PERMIT_TYPE") or "").strip().casefold()
        if not (number and IDENTIFIER.fullmatch(number) and address):
            continue
        if not (re.search(r"\bdemolition\b", work) or permit_type == "demolition folder (dm)"):
            continue
        key = (number, location_key(address))
        if key not in latest or revision(row) > revision(latest[key]):
            latest[key] = row

    result = []
    for row in latest.values():
        dates = [date for field in ("APPLICATION_DATE", "ISSUED_DATE")
                 if (date := to_date(row.get(field))) and date <= today]
        if dates and (today - max(dates)).days < HISTORY_DAYS:
            result.append((row, permit_address(row), max(dates)))
    return sorted(result, key=lambda item: (-item[2].toordinal(), item[1], item[0]["PERMIT_NUM"]))


def public_use(value: object) -> str | None:
    label = clean(value)
    return label if label and len(label) <= 120 and not CONTACT.search(label) else None


def public_record(row: dict, address: str, activity: dt.date, point: dict) -> dict:
    description = str(row.get("DESCRIPTION") or "")
    work = clean(row.get("WORK")) or "Demolition"
    proposed_use = public_use(row.get("PROPOSED_USE"))
    if proposed_use and re.match(r"^(demo|demolition|n/?a|none|unknown)(?:\b|$)", proposed_use, re.I):
        proposed_use = None
    purpose = next((label for pattern, label in PURPOSE if re.search(pattern, description, re.I)), None)
    builder = clean(row.get("BUILDER_NAME"))
    if not builder or len(builder) > 120 or not COMPANY.fullmatch(builder):
        builder = None

    status = clean(row.get("STATUS")) or "Status unlisted"
    filed = to_date(row.get("APPLICATION_DATE"))
    issued = to_date(row.get("ISSUED_DATE"))
    status_key = status.casefold()
    stage = "inspection" if status_key == "inspection" else (
        "issued" if issued and status_key in {"permit issued", "revision issued", "issued"} else "other"
    )
    number = row["PERMIT_NUM"].strip()
    point_coordinates = coordinates(point, address)
    return {
        "id": hashlib.sha256(f"{number}|{location_key(address)}".encode()).hexdigest()[:16],
        "number": number,
        "revision": str(revision(row)[0]).zfill(2) if revision(row)[0] >= 0 else None,
        "address": address,
        "work": work,
        "status": status,
        "stage": stage,
        "structure": public_use(row.get("STRUCTURE_TYPE")),
        "current_use": public_use(row.get("CURRENT_USE")),
        "proposed_use": proposed_use,
        "purpose": purpose,
        "builder": builder,
        "masonry_mentioned": bool(MATERIALS.search(description)),
        "filed": filed.isoformat() if filed else None,
        "issued": issued.isoformat() if issued else None,
        "activity": activity.isoformat(),
        "latitude": point_coordinates[0] if point_coordinates else None,
        "longitude": point_coordinates[1] if point_coordinates else None,
        "ward": clean(point.get("WARD_NAME")) if point_coordinates else None,
        "street_view": street_view_url(*point_coordinates) if point_coordinates else None,
        "maps": search_map_url(address),
    }


def point_id(row: dict) -> int:
    value = str(row.get("GEO_ID") or "")
    return int(value) if value.isascii() and value.isdecimal() else 0


def snapshot_path() -> Path:
    return config.DATA_DIR / "salvage-public.json"


def source_version() -> str | None:
    url = http.ckan_url("package_show", {"id": "building-permits-active-permits"})
    result = http.get_json(url, attempts=2, timeout=25)
    value = result.get("result", {}).get("last_refreshed")
    return value if isinstance(value, str) and value else None


def refresh(*, skip_if_current: bool = False) -> dict | None:
    version = source_version()
    if skip_if_current and version:
        try:
            deployed = http.get_json(config.SITE_URL + "/public/status.json", attempts=1, timeout=15)
        except (OSError, RuntimeError, ValueError):
            deployed = {}
        if deployed.get("salvage_source_version") == version and not deployed.get("preview"):
            return None
    now = dt.datetime.now(TORONTO)
    rows = download_permits()
    if not rows:
        raise ValueError("The active demolition feed unexpectedly returned no permits")
    recent = recent_permits(rows, now.date())
    points = download_points({value for row, _, _ in recent if (value := point_id(row))})
    snapshot = {
        "as_of": now.isoformat(),
        "today": now.date().isoformat(),
        "source_version": version,
        "permit_source": PERMIT_SOURCE,
        "address_source": ADDRESS_SOURCE,
        "permit_lookup": PERMIT_LOOKUP,
        "records": [public_record(row, address, date, points.get(point_id(row), {}))
                    for row, address, date in recent],
    }
    target = snapshot_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, encoding="utf-8", delete=False) as file:
        json.dump(snapshot, file, ensure_ascii=False)
    Path(file.name).replace(target)
    return snapshot


def snapshot() -> dict | None:
    path = snapshot_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def issued_feed(data: dict | None, origin: str) -> str:
    """RSS for recent active permits with an issue date, ordered by that date."""
    root = ElementTree.Element("rss", {"version": "2.0"})
    channel = ElementTree.SubElement(root, "channel")
    page = origin + "/salvage"
    ElementTree.SubElement(channel, "title").text = "Toronto demolition permits for salvage"
    ElementTree.SubElement(channel, "description").text = "Recently issued active City of Toronto demolition permits."
    ElementTree.SubElement(channel, "link").text = page
    if data:
        today = dt.date.fromisoformat(data["today"])
        issued = [record for record in data["records"] if record["issued"]
                  and record["stage"] in {"issued", "inspection"}
                  and 0 <= (today - dt.date.fromisoformat(record["issued"])).days < 14]
        for record in sorted(issued, key=lambda r: r["issued"], reverse=True):
            item = ElementTree.SubElement(channel, "item")
            date = dt.date.fromisoformat(record["issued"])
            ElementTree.SubElement(item, "title").text = record["address"] + " — " + record["work"]
            ElementTree.SubElement(item, "link").text = page + "#lead-" + record["id"]
            ElementTree.SubElement(item, "guid", {"isPermaLink": "false"}).text = record["id"] + "-" + date.isoformat()
            ElementTree.SubElement(item, "pubDate").text = email.utils.format_datetime(
                dt.datetime.combine(date, dt.time(), TORONTO))
            description = f"{record['number']}. Issued {date.isoformat()}. City status: {record['status']}."
            if use := record["proposed_use"]:
                description += f" Proposed use: {use}."
            ElementTree.SubElement(item, "description").text = description
    return ElementTree.tostring(root, encoding="unicode", xml_declaration=True)
