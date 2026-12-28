"""Publish a narrow snapshot of recent active City demolition permit records."""

from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import itertools
import json
import math
import re
import signal
from contextlib import contextmanager
import tempfile
import urllib.parse
from pathlib import Path
from urllib.parse import urlencode
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from demolition_watch import config
from demolition_watch.ingest.store import clean, to_date
from demolition_watch.sources import catalog, http

PERMIT_SOURCE = "https://open.toronto.ca/dataset/building-permits-active-permits/"
CLEARED_SOURCE = "https://open.toronto.ca/dataset/building-permits-cleared-permits/"
HERITAGE_SOURCE = "https://www.toronto.ca/city-government/planning-development/heritage-preservation/heritage-register/"
HERITAGE_QUERY = "https://gis.toronto.ca/arcgis/rest/services/cot_geospatial11/FeatureServer/56/query"
ADDRESS_SOURCE = "https://open.toronto.ca/dataset/address-points-municipal-toronto-one-address-repository/"
ADDRESS_RESOURCE = "0b3756af-9caf-4f0f-ac28-9c6617adede4"
PERMIT_LOOKUP = (
    "https://www.toronto.ca/services-payments/building-construction/building-permit/"
    "after-you-apply-for-a-building-permit/search-the-status-of-a-building-permit-application/"
)
HISTORY_DAYS = 365
PERMIT_FIELDS = (
    "PERMIT_NUM", "REVISION_NUM", "PERMIT_TYPE", "WORK", "STREET_NUM", "STREET_NAME",
    "STREET_TYPE", "STREET_DIRECTION", "GEO_ID", "APPLICATION_DATE", "ISSUED_DATE",
    "STATUS", "DESCRIPTION", "CURRENT_USE", "PROPOSED_USE", "STRUCTURE_TYPE", "BUILDER_NAME",
    "COMPLETED_DATE", "DEMOLITION",
)
IDENTIFIER = re.compile(r"[0-9A-Z][0-9A-Z /-]{1,39}", re.I)
COMPANY = re.compile(
    r"[\w&’'()., /-]+\b(?:Inc|Ltd|Limited|Corp|Corporation|ULC|LLC|LLP|Ltée)\.?$", re.I
)
MATERIALS = re.compile(r"\b(brick(?:work|s)?|masonry)\b", re.I)
MATERIAL_TAGS = (
    ("Brick / masonry", MATERIALS),
    ("Stone", re.compile(r"\b(?:stonework|limestone|sandstone|granite|stone)\b", re.I)),
    ("Timber / wood", re.compile(r"\b(?:timber|hardwood|wooden beams?|wood flooring)\b", re.I)),
    ("Doors / windows", re.compile(r"\b(?:doors?|windows?)\b", re.I)),
    ("Architectural metal", re.compile(r"\b(?:cast iron|wrought iron|metal railings?|ornamental metal)\b", re.I)),
    ("Flooring", re.compile(r"\b(?:flooring|floorboards?|parquet)\b", re.I)),
)
REPLACEMENT_WORK = re.compile(r"\b(?:new building|new (?:house|laneway|garden)|excavation|shoring|underpinning)\b", re.I)
COMPANION_FIELDS = (
    "_id", "GEO_ID", "PERMIT_NUM", "REVISION_NUM", "WORK", "STREET_NUM", "STREET_NAME",
    "STREET_TYPE", "STREET_DIRECTION", "APPLICATION_DATE", "ISSUED_DATE", "STATUS",
)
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


def download_permits(*, cleared_since: dt.date | None = None) -> list[dict]:
    """Include dedicated demolition folders and demolition work in other permits."""
    rows = {}
    resource = catalog.PERMIT_RESOURCES["cleared" if cleared_since else "active"]
    for field in ("WORK", "PERMIT_TYPE"):
        offset = 0
        while True:
            result = datastore(resource, q=json.dumps({field: "Demolition"}), limit=1000, offset=offset,
                               sort="COMPLETED_DATE desc, _id asc" if cleared_since else "_id asc",
                               fields=",".join(("_id", *PERMIT_FIELDS)))
            batch = result["records"]
            for row in batch:
                if cleared_since:
                    date = to_date(row.get("COMPLETED_DATE"))
                    if date is None or date < cleared_since:
                        continue
                    row["_cleared"] = True
                rows[row["_id"]] = row
            offset += len(batch)
            if offset >= result["total"]:
                break
            if not batch:
                raise ValueError("Toronto demolition permit pagination stopped early")
            if cleared_since and (last := to_date(batch[-1].get("COMPLETED_DATE"))) and last < cleared_since:
                break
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
        if key not in latest or (revision(row)[0], not row.get("_cleared"), revision(row)[1]) > (
            revision(latest[key])[0], not latest[key].get("_cleared"), revision(latest[key])[1]
        ):
            latest[key] = row

    result = []
    for row in latest.values():
        fields = ("APPLICATION_DATE", "ISSUED_DATE", "COMPLETED_DATE") if row.get("_cleared") else (
            "APPLICATION_DATE", "ISSUED_DATE")
        dates = [date for field in fields
                 if (date := to_date(row.get(field))) and date <= today]
        if dates and (today - max(dates)).days < HISTORY_DAYS:
            result.append((row, permit_address(row), max(dates)))
    return sorted(result, key=lambda item: (-item[2].toordinal(), item[1], item[0]["PERMIT_NUM"]))


def public_use(value: object) -> str | None:
    label = clean(value)
    return label if label and len(label) <= 120 and not CONTACT.search(label) else None


def demolition_scope(work: str, description: str) -> str:
    if re.search(r"\b(?:interior demolition|interior strip[- ]?out)\b", work + " " + description, re.I):
        return "Interior"
    if re.search(r"\b(?:partial demolition|demolish (?:a |the )?(?:existing )?(?:(?:brick|wooden|detached) )?"
                 r"(?:rear addition|addition|garage|shed)|"
                 r"(?:retain|retention of) (?:the |existing )?fa[cç]ade)\b", description, re.I):
        return "Partial or accessory structure"
    if re.search(r"\b(?:full demolition|demolish (?:the )?(?:entire|whole|existing single[- ]family dwelling|"
                 r"existing detached (?:house|dwelling)))\b", description, re.I):
        return "Whole building described"
    return "Scope unspecified"


def material_mentions(description: str) -> tuple[list[str], list[str]]:
    """Separate existing/removal context from other material mentions."""
    existing, other = set(), set()
    # A new-build clause often follows the removal clause in the same sentence.
    clauses = re.split(r"[;.!\n]|\bto (?:build|construct|erect)\b|\b(?:new|proposed) (?:construction|building)\b",
                       description, flags=re.I)
    for clause in clauses:
        for label, pattern in MATERIAL_TAGS:
            for match in pattern.finditer(clause):
                before = clause[max(0, match.start() - 48):match.start()]
                after = clause[match.end():match.end() + 40]
                if re.search(r"\b(?:new|proposed|install|installation|replace)\b", before, re.I):
                    other.add(label)
                elif re.search(r"\b(?:existing|remove|removal of|dismantle|demolish|salvage)\b", before, re.I) or (
                    re.search(r"\b(?:to be removed|to be salvaged|to be demolished)\b", after, re.I)
                ):
                    existing.add(label)
                else:
                    other.add(label)
    return sorted(existing), sorted(other - existing)


def area_square_metres(value: object) -> int | None:
    try:
        area = float(str(value))
    except ValueError:
        return None
    return round(area) if math.isfinite(area) and area >= 1 else None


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
    if row.get("_cleared"):
        stage = "cleared"
    number = row["PERMIT_NUM"].strip()
    point_coordinates = coordinates(point, address)
    existing_materials, other_materials = material_mentions(description)
    closed = to_date(row.get("COMPLETED_DATE")) if stage == "cleared" else None
    return {
        "id": hashlib.sha256(f"{number}|{location_key(address)}".encode()).hexdigest()[:16],
        "number": number,
        "revision": str(revision(row)[0]).zfill(2) if revision(row)[0] >= 0 else None,
        "address": address,
        "work": work,
        "scope": demolition_scope(work, description),
        "demolition_area": area_square_metres(row.get("DEMOLITION")),
        "status": status,
        "stage": stage,
        "structure": public_use(row.get("STRUCTURE_TYPE")),
        "current_use": public_use(row.get("CURRENT_USE")),
        "proposed_use": proposed_use,
        "purpose": purpose,
        "builder": builder,
        "masonry_mentioned": bool(MATERIALS.search(description)),
        "existing_materials": existing_materials,
        "other_materials": other_materials,
        "filed": filed.isoformat() if filed else None,
        "issued": issued.isoformat() if issued else None,
        "closed": closed.isoformat() if closed else None,
        "source": CLEARED_SOURCE if closed else PERMIT_SOURCE,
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


def companion_permits(ids: set[int]) -> dict[int, list[dict]]:
    """Collect other records by municipal address point, separately from the demolition."""
    matches = {}
    for batch in itertools.batched(sorted(ids), 40):
        offset = 0
        while True:
            result = datastore(catalog.PERMIT_RESOURCES["active"],
                               filters=json.dumps({"GEO_ID": [str(value) for value in batch]}),
                               fields=",".join(COMPANION_FIELDS),
                               sort="_id asc", limit=1000, offset=offset)
            records = result["records"]
            for row in records:
                if REPLACEMENT_WORK.search(str(row.get("WORK") or "")):
                    matches.setdefault(point_id(row), []).append(row)
            offset += len(records)
            if offset >= result["total"]:
                break
            if not records:
                raise ValueError("Toronto companion permit pagination stopped early")
    return matches


def related_permits(rows: list[dict], address: str, permit_number: str) -> list[dict]:
    matches = {}
    for row in rows:
        number = clean(row.get("PERMIT_NUM"))
        if not number or number == permit_number or not IDENTIFIER.fullmatch(number):
            continue
        if location_key(permit_address(row)) != location_key(address):
            continue
        if number not in matches or revision(row) > revision(matches[number]):
            matches[number] = row
    ordered = sorted(matches.values(), key=lambda row: (str(row.get("APPLICATION_DATE") or ""), row["PERMIT_NUM"]),
                     reverse=True)
    return [{
        "number": row["PERMIT_NUM"], "work": clean(row.get("WORK")),
        "status": clean(row.get("STATUS")), "filed": row.get("APPLICATION_DATE"), "issued": row.get("ISSUED_DATE"),
    } for row in ordered[:4]]


def heritage_register() -> dict[str, list[str]]:
    by_address = {}
    offset = 0
    while True:
        result = http.get_json(HERITAGE_QUERY + "?" + urlencode({
            "f": "json", "where": "1=1", "outFields": "ADDRESS,STATUS", "returnGeometry": "false",
            "orderByFields": "OBJECTID", "resultOffset": offset, "resultRecordCount": 2000,
        }), attempts=2, timeout=20)
        rows = result.get("features")
        if not isinstance(rows, list):
            raise ValueError("Toronto Heritage Register returned an invalid response")
        for item in rows:
            row = item["attributes"]
            if row.get("ADDRESS") and row.get("STATUS"):
                by_address.setdefault(location_key(row["ADDRESS"]), set()).add(row["STATUS"])
        if not result.get("exceededTransferLimit"):
            break
        if not rows:
            raise ValueError("Toronto Heritage Register pagination stopped early")
        offset += len(rows)
    return {key: sorted(values) for key, values in by_address.items()}


ROLE_ORDER = (
    ("demolition contractor", 0),
    ("awarded prime contractor for demolition", 1),
    ("general contractor", 2),
    ("developer", 3),
    ("applicant", 4),
    ("project office", 5),
    ("community office", 5),
)
NUMBERED = re.compile(r"^\s*\d{3,}\b")
AGENCY = re.compile(
    r"\b(metrolinx|city of toronto|toronto transit|tTC|createto|infrastructure ontario|"
    r"province of ontario|government of canada)\b",
    re.I,
)


def contact_type(contact: dict) -> str:
    """Named company, numbered company, or public agency. Declared wins."""
    declared = str(contact.get("type") or "").strip().lower()
    if declared in {"named", "numbered", "agency"}:
        return declared
    business = str(contact.get("business") or "")
    if NUMBERED.match(business):
        return "numbered"
    if AGENCY.search(business):
        return "agency"
    return "named"


def _role_rank(role: str | None) -> int:
    text = (role or "").lower()
    for name, rank in ROLE_ORDER:
        if name in text:
            return rank
    return 6


def project_contacts(project: dict) -> list[dict]:
    """Every contact for a project, most specific role first.

    Accepts either a single flat contact (the original shape) or a `contacts`
    list, so older entries keep working.
    """
    raw = project.get("contacts")
    if not raw:
        raw = [{key: value for key, value in project.items()
                if key not in ("permits", "contacts", "project")}]
    contacts, seen = [], set()
    for item in raw:
        contact = {key: value for key, value in item.items() if key != "permits"}
        contact["type"] = contact_type(contact)
        key = ((contact.get("business") or "").lower(), (contact.get("role") or "").lower())
        if key in seen:
            continue
        seen.add(key)
        contacts.append(contact)
    contacts.sort(key=lambda item: (_role_rank(item.get("role")), (item.get("business") or "").lower()))
    return contacts


def attach_project_contacts(records: list[dict]) -> None:
    """Attach individually researched business referrals to their documented permits."""
    path = Path(__file__).with_name("salvage_project_contacts.json")
    projects = json.loads(path.read_text(encoding="utf-8"))
    by_permit = {}
    for project in projects:
        permits = project["permits"]
        people = project_contacts(project)
        if not people:
            continue
        for number, address in permits.items():
            # First project wins, so a later entry cannot silently remap a permit.
            by_permit.setdefault(
                number, (address, people, sorted(permits.values()), project.get("project"))
            )
    for record in records:
        entry = by_permit.get(record["number"])
        if entry and location_key(entry[0]) == location_key(record["address"]):
            _, people, addresses, name = entry
            record["project_contacts"] = people
            record["project_contact"] = people[0]
            record["project_addresses"] = addresses
            record["project_name"] = name
            record["contact_roles"] = sorted({(item.get("role") or "").lower() for item in people})
            record["contact_types"] = sorted({item["type"] for item in people})
            if record.get("stage") != "cleared":
                awards = [dt.date.fromisoformat(item["awarded_on"]) for item in people if item.get("awarded_on")]
                if awards:
                    record["demolition_awarded"] = max(awards).isoformat()


HAMILTON_TABLE = (
    "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/"
    "Building_and_Demolition_Permits_2017_to_Present/FeatureServer/6"
)


def download_hamilton_permits(since: dt.date) -> list[dict]:
    """Hamilton publishes demolition permits as a table, with no coordinates.

    Its date fields reject server-side comparisons, so fetch the demolition
    rows newest-first and stop once the page is older than the window.
    """
    rows: list[dict] = []
    offset = 0
    while True:
        params = {
            "where": "WORKCLASS LIKE '%Demolition%'",
            "outFields": "*",
            "resultOffset": offset,
            "resultRecordCount": 2000,
            "orderByFields": "APPLIEDDATE DESC",
            "f": "json",
        }
        payload = http.get_json(f"{HAMILTON_TABLE}/query?{urllib.parse.urlencode(params)}")
        batch = [feature["attributes"] for feature in payload.get("features", [])]
        if not batch:
            return rows
        rows.extend(batch)
        oldest = to_date(batch[-1].get("APPLIEDDATE")) or to_date(batch[-1].get("ISSUEDDATE"))
        if len(batch) < 2000 or (oldest and oldest < since):
            return [
                row for row in rows
                if (to_date(row.get("ISSUEDDATE")) or to_date(row.get("APPLIEDDATE")) or since) >= since
            ]
        offset += 2000


def hamilton_record(row: dict) -> dict | None:
    address = clean(row.get("ORIGINALADDRESS1"))
    number = clean(row.get("PERMITNUMBER"))
    if not address or not number:
        return None
    applied = to_date(row.get("APPLIEDDATE"))
    issued = to_date(row.get("ISSUEDDATE"))
    activity = issued or applied
    if not activity:
        return None
    status = clean(row.get("STATUSCURRENT")) or "Status unlisted"
    workclass = (row.get("WORKCLASS") or "").lower()
    scope = "Partial or accessory structure" if "partial" in workclass else "Whole building described"
    closed = status.lower() in ("closed", "cancelled", "canceled")
    record = {
        "id": hashlib.sha256(f"hamilton|{number}".encode()).hexdigest()[:16],
        "number": number,
        "revision": None,
        "address": f"{address.upper()}, HAMILTON",
        "city": "Hamilton",
        "work": "Demolition",
        "scope": scope,
        "status": status,
        "stage": "cleared" if closed else ("issued" if issued else "other"),
        "structure": clean(row.get("PERMITCLASS")),
        "current_use": None,
        "proposed_use": None,
        "purpose": None,
        "builder": None,
        "masonry_mentioned": bool(MATERIALS.search(row.get("DESCRIPTION") or "")),
        "existing_materials": [],
        "other_materials": [],
        "filed": applied.isoformat() if applied else None,
        "issued": issued.isoformat() if issued else None,
        "closed": to_date(row.get("COMPLETEDDATE")).isoformat() if closed and to_date(row.get("COMPLETEDDATE")) else None,
        "source": HAMILTON_TABLE.rsplit("/", 1)[0],
        "activity": activity.isoformat(),
        "latitude": None,
        "longitude": None,
        "ward": None,
        "street_view": None,
        "maps": search_map_url(f"{address}, Hamilton"),
        "demolition_area": None,
        "rental_building": None,
        "heritage": [],
        "related": [],
        "same_permit_addresses": [],
        "description": clean(row.get("DESCRIPTION")),
    }
    return record


MISSISSAUGA_TABLE = (
    "https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/"
    "Issued_Building_Permits/FeatureServer/0"
)


def download_mississauga_permits(since: dt.date) -> list[dict]:
    """Mississauga flags demolition explicitly and publishes coordinates."""
    rows: list[dict] = []
    offset = 0
    while True:
        params = {
            "where": "DEMO = 'Y'",
            "outFields": "*",
            "resultOffset": offset,
            "resultRecordCount": 2000,
            "orderByFields": "APPLICATION_DATE DESC",
            "f": "json",
        }
        payload = http.get_json(f"{MISSISSAUGA_TABLE}/query?{urllib.parse.urlencode(params)}")
        batch = [feature["attributes"] for feature in permit_features(payload, "Mississauga")]
        if not batch:
            return rows
        rows.extend(batch)
        oldest = to_date(batch[-1].get("ISSUE_DATE")) or to_date(batch[-1].get("APPLICATION_DATE"))
        if len(batch) < 2000 or (oldest and oldest < since):
            return [
                row for row in rows
                if (to_date(row.get("ISSUE_DATE")) or to_date(row.get("APPLICATION_DATE")) or since) >= since
            ]
        offset += 2000


def mississauga_record(row: dict) -> dict | None:
    address = clean(row.get("ADDRESS"))
    number = clean(row.get("BP_NO"))
    if not address or not number:
        return None
    applied = to_date(row.get("APPLICATION_DATE"))
    issued = to_date(row.get("ISSUE_DATE"))
    activity = issued or applied
    if not activity:
        return None
    status = clean(row.get("STATUS")) or "Status unlisted"
    closed_date = to_date(row.get("COMPLETE_DATE"))
    description = row.get("DESCRIPTION") or ""
    scope = "Interior" if "interior" in description.lower() else "Whole building described"
    latitude = row.get("LATITUDE") if isinstance(row.get("LATITUDE"), (int, float)) else None
    longitude = row.get("LONGITUDE") if isinstance(row.get("LONGITUDE"), (int, float)) else None
    closed = "COMPLETED" in status.upper() or closed_date is not None
    return {
        "id": hashlib.sha256(f"mississauga|{number}".encode()).hexdigest()[:16],
        "number": number,
        "revision": None,
        "address": f"{address.upper()}, MISSISSAUGA",
        "city": "Mississauga",
        "work": "Demolition",
        "scope": scope,
        "status": status.title(),
        "stage": "cleared" if closed else ("issued" if issued else "other"),
        "structure": clean(row.get("BLDG_TYPE")),
        "current_use": None,
        "proposed_use": None,
        "purpose": None,
        "builder": None,
        "masonry_mentioned": bool(MATERIALS.search(description)),
        "existing_materials": [],
        "other_materials": [],
        "filed": applied.isoformat() if applied else None,
        "issued": issued.isoformat() if issued else None,
        "closed": closed_date.isoformat() if closed_date else None,
        "source": MISSISSAUGA_TABLE.rsplit("/", 1)[0],
        "activity": activity.isoformat(),
        "latitude": latitude,
        "longitude": longitude,
        "ward": f"Ward {row['WARD']}" if row.get("WARD") else None,
        "street_view": street_view_url(latitude, longitude) if latitude and longitude else None,
        "maps": search_map_url(f"{address}, Mississauga"),
        "demolition_area": None,
        "rental_building": None,
        "heritage": [],
        "related": [],
        "same_permit_addresses": [],
        "description": clean(description),
        "units": clean(row.get("RES_UNITS")),
    }


BRAMPTON_PERMITS = (
    "https://maps1.brampton.ca/arcgis/rest/services/"
    "BuildingPermit/Building_Permits/MapServer/0"
)


def download_brampton_permits(since: dt.date) -> list[dict]:
    """Brampton publishes demolition work as a permit type, with coordinates."""
    features: list[dict] = []
    offset = 0
    while True:
        params = {
            "where": "WORKDESC LIKE '%Demolition%'",
            "outFields": "*",
            "returnGeometry": "true",
            "outSR": "4326",
            "resultOffset": offset,
            "resultRecordCount": 2000,
            "orderByFields": "INDATE DESC",
            "f": "json",
        }
        payload = http.get_json(f"{BRAMPTON_PERMITS}/query?{urllib.parse.urlencode(params)}",
                                attempts=2, timeout=20)
        batch = permit_features(payload, "Brampton")
        if not batch:
            return features
        features.extend(batch)
        oldest = to_date(batch[-1]["attributes"].get("INDATE"))
        if len(batch) < 2000 or (oldest and oldest < since):
            return [
                feature for feature in features
                if (to_date(feature["attributes"].get("ISSUEDATE"))
                    or to_date(feature["attributes"].get("INDATE")) or since) >= since
            ]
        offset += 2000


def brampton_record(feature: dict) -> dict | None:
    row = feature.get("attributes") or {}
    address = clean(row.get("ADDRESS"))
    number = clean(row.get("PERMITNUMBER"))
    if not address or not number:
        return None
    address = address.split(",")[0].strip()
    applied = to_date(row.get("INDATE"))
    issued = to_date(row.get("ISSUEDATE"))
    activity = issued or applied
    if not activity:
        return None
    status = clean(row.get("STATUSDESC")) or "Status unlisted"
    subtype = (row.get("SUBDESC") or "").lower()
    description = row.get("WORKDESC") or ""
    scope = "Partial or accessory structure" if "accessory" in subtype else "Whole building described"
    latitude = (feature.get("geometry") or {}).get("y")
    longitude = (feature.get("geometry") or {}).get("x")
    if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
        latitude = longitude = None
    closed = status.lower() in ("closed", "cancelled", "canceled")
    return {
        "id": hashlib.sha256(f"brampton|{number}".encode()).hexdigest()[:16],
        "number": number,
        "revision": None,
        "address": f"{address.upper()}, BRAMPTON",
        "city": "Brampton",
        "work": "Demolition",
        "scope": scope,
        "status": status,
        "stage": "cleared" if closed else ("issued" if issued else "other"),
        "structure": clean(row.get("SUBDESC")),
        "current_use": None,
        "proposed_use": None,
        "purpose": None,
        "builder": clean(row.get("CONTRACTOR")),
        "masonry_mentioned": bool(MATERIALS.search(description)),
        "existing_materials": [],
        "other_materials": [],
        "filed": applied.isoformat() if applied else None,
        "issued": issued.isoformat() if issued else None,
        "closed": None,
        "source": BRAMPTON_PERMITS.rsplit("/", 1)[0],
        "activity": activity.isoformat(),
        "latitude": latitude,
        "longitude": longitude,
        "ward": None,
        "street_view": street_view_url(latitude, longitude) if latitude and longitude else None,
        "maps": search_map_url(f"{address}, Brampton"),
        "demolition_area": None,
        "rental_building": None,
        "heritage": [],
        "related": [],
        "same_permit_addresses": [],
        "description": clean(description),
        "units": clean(row.get("DWELLINGS")),
    }


OAKVILLE_PERMITS = (
    "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/"
    "Issued_Building_Permits/FeatureServer/0"
)


def download_oakville_permits(since: dt.date) -> list[dict]:
    features: list[dict] = []
    offset = 0
    while True:
        params = {
            "where": "Worktype = 'Demolition'",
            "outFields": "*",
            "returnGeometry": "true",
            "outSR": "4326",
            "resultOffset": offset,
            "resultRecordCount": 2000,
            "orderByFields": "ISSUEDATE DESC",
            "f": "json",
        }
        payload = http.get_json(f"{OAKVILLE_PERMITS}/query?{urllib.parse.urlencode(params)}")
        batch = permit_features(payload, "Oakville")
        if not batch:
            return features
        features.extend(batch)
        oldest = to_date(batch[-1]["attributes"].get("ISSUEDATE"))
        if len(batch) < 2000 or (oldest and oldest < since):
            return [
                feature for feature in features
                if (to_date(feature["attributes"].get("ISSUEDATE")) or since) >= since
            ]
        offset += 2000


def oakville_record(feature: dict) -> dict | None:
    row = feature.get("attributes") or {}
    number = clean(row.get("FOLDERRSN"))
    house = clean(row.get("PROPHOUSE"))
    street = " ".join(part for part in (clean(row.get("PROPSTREET")), clean(row.get("PROPSTREETTYPE"))) if part)
    if not number or not house or not street:
        return None
    issued = to_date(row.get("ISSUEDATE"))
    if not issued:
        return None
    status = clean(row.get("Status")) or "Status unlisted"
    subtype = row.get("Subtype") or ""
    description = row.get("FOLDERDESCRIPTION") or ""
    scope = "Partial or accessory structure" if "accessory" in description.lower() else "Whole building described"
    latitude = (feature.get("geometry") or {}).get("y")
    longitude = (feature.get("geometry") or {}).get("x")
    if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
        latitude = longitude = None
    closed = status.lower() in ("closed", "cancelled", "canceled")
    return {
        "id": hashlib.sha256(f"oakville|{number}".encode()).hexdigest()[:16],
        "number": f"oakville-{number}",
        "revision": None,
        "address": f"{house} {street}, OAKVILLE".upper(),
        "city": "Oakville",
        "work": "Demolition",
        "scope": scope,
        "status": status,
        "stage": "cleared" if closed else "issued",
        "structure": clean(subtype),
        "current_use": None,
        "proposed_use": None,
        "purpose": None,
        "builder": None,
        "masonry_mentioned": bool(MATERIALS.search(description)),
        "existing_materials": [],
        "other_materials": [],
        "filed": issued.isoformat(),
        "issued": issued.isoformat(),
        "closed": None,
        "source": OAKVILLE_PERMITS.rsplit("/", 1)[0],
        "activity": issued.isoformat(),
        "latitude": latitude,
        "longitude": longitude,
        "ward": None,
        "street_view": street_view_url(latitude, longitude) if latitude and longitude else None,
        "maps": search_map_url(f"{house} {street}, Oakville"),
        "demolition_area": None,
        "rental_building": None,
        "heritage": [],
        "related": [],
        "same_permit_addresses": [],
        "description": clean(description),
        "units": None,
    }


def snapshot_path() -> Path:
    return config.DATA_DIR / "salvage-public.json"


def permit_features(payload: dict, city: str) -> list[dict]:
    features = payload.get("features")
    if "error" in payload or not isinstance(features, list):
        raise ValueError(f"{city} returned an invalid demolition permit response")
    return features


@contextmanager
def _deadline(seconds: int):
    """Bound the whole paginated operation on the Linux release runner."""
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def expired(*_):
        raise TimeoutError("permit source exceeded its time budget")

    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _toronto_records(now: dt.datetime, unavailable: list[str]) -> list[dict]:
    with _deadline(150):
        rows = download_permits()
    if not rows:
        raise ValueError("The active demolition feed unexpectedly returned no permits")
    with _deadline(150):
        rows.extend(download_permits(cleared_since=now.date() - dt.timedelta(days=HISTORY_DAYS - 1)))
    recent = recent_permits(rows, now.date())
    def optional(name, fetch):
        try:
            with _deadline(90):
                return fetch()
        except Exception as error:
            print(f"::warning::{name} unavailable ({type(error).__name__})")
            unavailable.append(name)
            return {}

    points = optional("Toronto address points", lambda: download_points(
        {value for row, _, _ in recent if (value := point_id(row))}))
    companion = optional("Toronto related permits", lambda: companion_permits(
        {point_id(row) for row, _, _ in recent if point_id(row) and not row.get("_cleared")}))
    heritage = optional("Toronto heritage", heritage_register)
    records = []
    addresses_by_permit = {}
    for row, address, date in recent:
        record = public_record(row, address, date, points.get(point_id(row), {}))
        record["related"] = related_permits(companion.get(point_id(row), []), address, record["number"])
        record["heritage"] = heritage.get(location_key(address), [])
        record.setdefault("city", "Toronto")
        records.append(record)
        addresses_by_permit.setdefault(record["number"], set()).add(address)
    for record in records:
        record["same_permit_addresses"] = sorted(addresses_by_permit[record["number"]] - {record["address"]})
    return records


def refresh(*, skip_if_current: bool = False) -> dict | None:
    now = dt.datetime.now(TORONTO)
    since = now.date() - dt.timedelta(days=HISTORY_DAYS - 1)
    previous = snapshot() or {}
    records = []
    checked = {}
    failed = []
    unavailable = []
    for city, download, build_record in (
        ("Toronto", None, None),
        ("Mississauga", download_mississauga_permits, mississauga_record),
        ("Brampton", download_brampton_permits, brampton_record),
        ("Oakville", download_oakville_permits, oakville_record),
    ):
        old = [r for r in previous.get("records", []) if r["city"] == city]
        try:
            if city == "Toronto":
                batch = _toronto_records(now, unavailable)
            else:
                with _deadline(120):
                    batch = [record for row in download(since) if (record := build_record(row))]
            if not batch and (old or city == "Toronto"):
                raise ValueError("unexpected empty permit response")
        except Exception as error:
            print(f"::warning::{city} permits unavailable ({type(error).__name__}), retaining {len(old)} records")
            failed.append(city)
            batch = old
            checked[city] = previous.get("city_as_of", {}).get(city, previous.get("as_of") if old else None)
        else:
            checked[city] = now.isoformat()
        records.extend(batch)
    if not records:
        raise ValueError("No usable demolition permit records")

    # Hamilton's open permit table was last updated in December 2023, so it
    # contributes nothing to a rolling 12-month window. Its adapter and tests
    # are kept for when the city republishes.
    attach_project_contacts(records)
    records.sort(key=lambda item: (max(item["activity"], item.get("demolition_awarded", "")),
                                   item["address"], item["city"], item["number"]), reverse=True)
    today = now.date().isoformat()
    version = hashlib.sha256(json.dumps([today, records, failed, unavailable], sort_keys=True).encode()).hexdigest()
    if skip_if_current:
        try:
            deployed = http.get_json(config.SITE_URL + "/public/status.json", attempts=1, timeout=15)
        except (OSError, RuntimeError, ValueError):
            deployed = {}
        if deployed.get("salvage_source_version") == version and not deployed.get("preview"):
            return None
    result = {
        "as_of": max(value for value in checked.values() if value),
        "city_as_of": checked,
        "failed_cities": failed,
        "unavailable_details": unavailable,
        "today": today,
        "source_version": version,
        "permit_source": PERMIT_SOURCE,
        "cleared_source": CLEARED_SOURCE,
        "heritage_source": HERITAGE_SOURCE,
        "address_source": ADDRESS_SOURCE,
        "permit_lookup": PERMIT_LOOKUP,
        "records": records,
        "cities": sorted({record["city"] for record in records}),
    }
    target = snapshot_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, encoding="utf-8", delete=False) as file:
        json.dump(result, file, ensure_ascii=False)
    Path(file.name).replace(target)
    return result


def snapshot() -> dict | None:
    path = snapshot_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def issued_feed(data: dict | None, origin: str) -> str:
    """RSS for recent active permits with an issue date, ordered by that date."""
    root = ElementTree.Element("rss", {"version": "2.0"})
    channel = ElementTree.SubElement(root, "channel")
    page = origin + "/salvage"
    ElementTree.SubElement(channel, "title").text = "Demolition permits for salvage"
    ElementTree.SubElement(channel, "description").text = "Recently issued demolition permits in the cities covered."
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
