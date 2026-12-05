#!/usr/bin/env python3
"""Reproduce the Phase 0 data-feasibility numbers.

Uses only the Python standard library and public, unauthenticated City of
Toronto endpoints. No credentials are required.

    python3 scripts/verify_sources.py
    python3 scripts/verify_sources.py --deep

The default run is quick (a handful of requests). --deep adds the trailing-year
address match and the classification-recall test against the City's approved
rental demolition list; it downloads a few thousand records and takes longer.

Counts change as the City updates its data. The Phase 0 report records the
values observed on 2026-12-04.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import statistics
import sys
import urllib.parse
import urllib.request

CKAN_API = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"
AIC_LAYER = (
    "https://services3.arcgis.com/b9WvedVPoizGfvfD/ArcGIS/rest/services/"
    "COTGEO_IBMS_AIC_POINT/FeatureServer/0"
)
USER_AGENT = (
    "DemolitionWatch-Phase0-Probe/0.1 "
    "(+https://github.com/demolition-watch; data feasibility check)"
)

DEVELOPMENT_APPLICATIONS = {
    "package": "development-applications",
    "datastore": "8907d8ed-c515-4ce9-b674-9f8c6eefcf0d",
}
APARTMENT_BUILDINGS = {
    "package": "apartment-building-registration",
    "datastore": "3ad76a8c-0518-4df2-b94e-8c747d62f8c1",
}
RENTAL_DEMOLITIONS = {
    "package": "demolition-and-replacement-of-rental-housing-units",
    "datastore": "3ad8e86d-f166-4279-85e8-69b752248c16",
}

ADDRESS_SUFFIXES = {
    "STREET": "ST", "ST": "ST", "AVENUE": "AVE", "AVE": "AVE",
    "ROAD": "RD", "RD": "RD", "DRIVE": "DR", "DR": "DR",
    "BOULEVARD": "BLVD", "BLVD": "BLVD", "CRESCENT": "CRES", "CRES": "CRES",
    "COURT": "CRT", "CRT": "CRT", "PLACE": "PL", "PL": "PL",
    "TERRACE": "TER", "TER": "TER", "PARKWAY": "PKWY", "PKWY": "PKWY",
    "HIGHWAY": "HWY", "HWY": "HWY", "SQUARE": "SQ", "SQ": "SQ",
    "TRAIL": "TRL", "TRL": "TRL", "GARDENS": "GDNS", "GDNS": "GDNS",
    "GATE": "GT", "GT": "GT", "CIRCLE": "CIR", "CIR": "CIR",
}


# --------------------------------------------------------------------------
# HTTP helpers
# --------------------------------------------------------------------------

def get_json(url: str, parameters: dict[str, str] | None = None,
             timeout: int = 90) -> dict:
    if parameters:
        url = url + "?" + urllib.parse.urlencode(parameters)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def ckan(action: str, **parameters: str) -> dict:
    payload = get_json(f"{CKAN_API}/{action}", parameters)
    if not payload.get("success"):
        raise RuntimeError(f"CKAN {action} failed: {payload}")
    return payload["result"]


def ckan_records(resource_id: str, limit: int = 500, offset: int = 0,
                 sort: str | None = None,
                 fields: str | None = None) -> dict:
    parameters = {
        "resource_id": resource_id,
        "limit": str(limit),
        "offset": str(offset),
    }
    if sort:
        parameters["sort"] = sort
    if fields:
        parameters["fields"] = fields
    return ckan("datastore_search", **parameters)


def aic_query(where: str, out_fields: str, count_only: bool = False,
              offset: int = 0, page_size: int = 2000) -> dict:
    parameters = {
        "where": where,
        "outFields": out_fields,
        "returnGeometry": "false",
        "f": "json",
    }
    if count_only:
        parameters["returnCountOnly"] = "true"
    else:
        parameters["resultOffset"] = str(offset)
        parameters["resultRecordCount"] = str(page_size)
        parameters["orderByFields"] = "FOLDERRSN ASC"
    return get_json(AIC_LAYER + "/query", parameters)


def aic_features(where: str, out_fields: str) -> list[dict]:
    features: list[dict] = []
    offset = 0
    while True:
        payload = aic_query(where, out_fields, offset=offset)
        batch = payload.get("features", [])
        features.extend(feature["attributes"] for feature in batch)
        if len(batch) < 2000:
            return features
        offset += 2000


# --------------------------------------------------------------------------
# Address normalisation (deliberately simple; documents its own limits)
# --------------------------------------------------------------------------

def parse_addresses(text: str) -> list[tuple[set[int], str]]:
    """Return (house numbers, street key) pairs for an address string.

    Handles ranges ("181-183 GERRARD ST E") and lists where later entries
    inherit the street ("75, 77, 83 MUTUAL ST").
    """
    if not text:
        return []
    results: list[tuple[set[int], str]] = []
    pending_numbers: list[int] = []
    for part in re.split(r",|\band\b", text):
        cleaned = part.upper().replace("#", " ")
        cleaned = re.sub(r"[^A-Z0-9\- ]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        match = re.match(r"^(\d+)(?:\s*-\s*(\d+))?\s*(.*)$", cleaned)
        if not match:
            continue
        numbers = {int(match.group(1))}
        if match.group(2):
            low, high = int(match.group(1)), int(match.group(2))
            if 0 < high - low <= 200:
                numbers = set(range(low, high + 1))
        remainder = match.group(3).strip()
        if not remainder:
            pending_numbers.extend(numbers)
            continue
        tokens = [ADDRESS_SUFFIXES.get(token, token)
                  for token in remainder.split()]
        if "TORONTO" in tokens:
            tokens = tokens[:tokens.index("TORONTO")]
        key = " ".join(tokens)
        if pending_numbers:
            numbers |= set(pending_numbers)
            pending_numbers = []
        results.append((numbers, key))
    return results


def street_key(text: str) -> tuple[int, str] | None:
    parsed = parse_addresses(text)
    if not parsed:
        return None
    numbers, key = parsed[0]
    if not key:
        return None
    return min(numbers), key


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def check_development_applications() -> None:
    print("Development Applications (CKAN open data)")
    latest = ckan_records(
        DEVELOPMENT_APPLICATIONS["datastore"], limit=1,
        sort='"DATE_SUBMITTED" desc', fields="DATE_SUBMITTED,APPLICATION#",
    )
    total = latest["total"]
    record = latest["records"][0]
    metadata = ckan("package_show", id=DEVELOPMENT_APPLICATIONS["package"])
    print(f"  rows: {total:,}")
    print(f"  latest submission: {record['DATE_SUBMITTED'][:10]}"
          f" ({record['APPLICATION#']})")
    print(f"  refresh rate: {metadata.get('refresh_rate')}")
    print(f"  licence: {metadata.get('license_id')}")


def check_aic_layer() -> None:
    print("\nAIC ArcGIS layer (live detection source)")
    count = aic_query("1=1", "", count_only=True)["count"]
    layer_metadata = get_json(AIC_LAYER, {"f": "json"})
    edited = layer_metadata.get("editingInfo", {}).get("lastEditDate")
    edited_text = (
        dt.datetime.fromtimestamp(edited / 1000, tz=dt.timezone.utc)
        .isoformat(timespec="seconds")
        if edited else "unknown"
    )
    twelve_months_ago = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    recent = aic_query(
        f"SUBMIT_DATE >= DATE '{twelve_months_ago}'", "", count_only=True
    )["count"]
    print(f"  records: {count:,}")
    print(f"  last edit: {edited_text}")
    print(f"  submissions in trailing 12 months: {recent:,} rows")


def check_rentsafe() -> None:
    print("\nRentSafeTO Apartment Building Registration")
    page = ckan_records(APARTMENT_BUILDINGS["datastore"], limit=4000,
                        fields="SITE_ADDRESS,CONFIRMED_UNITS,PROPERTY_TYPE,WARD")
    records = page["records"]
    units = []
    for record in records:
        value = record.get("CONFIRMED_UNITS")
        if value not in (None, ""):
            try:
                units.append(int(float(value)))
            except ValueError:
                pass
    print(f"  buildings: {len(records):,}")
    print(f"  confirmed units: {sum(units):,}")
    print(f"  property types: "
          f"{dict(collections.Counter(r.get('PROPERTY_TYPE') for r in records))}")


def check_rental_demolitions() -> None:
    print("\nDemolition and Replacement of Rental Housing Units (approved)")
    page = ckan_records(RENTAL_DEMOLITIONS["datastore"], limit=500,
                        sort='"City Council Approval Date" desc')
    records = page["records"]
    years = collections.Counter(
        (record.get("City Council Approval Date") or "")[:4] for record in records
    )
    latest = next(
        (record for record in records if record.get("City Council Approval Date")),
        None,
    )
    print(f"  approved records: {page['total']:,}")
    if latest:
        print(f"  latest approval: {latest['City Council Approval Date']}"
              f" ({latest['IBMS Address'].strip()})")
    print("  approvals by year: "
          + ", ".join(f"{year}: {years[year]}" for year in sorted(years) if year))


def deep_analysis() -> None:
    twelve_months_ago = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    applications = aic_features(
        f"SUBMIT_DATE >= DATE '{twelve_months_ago}'",
        "FOLDERRSN,FULL_ADDRESS,APPLICATION_TYPE,FOLDERTYPE_DESC",
    )
    unique_applications = {row["FOLDERRSN"]: row for row in applications}

    buildings = ckan_records(
        APARTMENT_BUILDINGS["datastore"], limit=4000,
        fields="SITE_ADDRESS,CONFIRMED_UNITS,RSN",
    )["records"]
    building_index: dict[tuple[int, str], list[dict]] = collections.defaultdict(list)
    for building in buildings:
        for numbers, key in parse_addresses(building.get("SITE_ADDRESS") or ""):
            if not key:
                continue
            for number in numbers:
                building_index[(number, key)].append(building)

    def match_application(address: str) -> list[dict]:
        matches: list[dict] = []
        for numbers, key in parse_addresses(address or ""):
            for number in numbers:
                matches.extend(building_index.get((number, key), []))
        return matches

    matched = {
        folder: row for folder, row in unique_applications.items()
        if match_application(row["FULL_ADDRESS"])
    }
    touched: dict[str, dict] = {}
    for row in matched.values():
        for building in match_application(row["FULL_ADDRESS"]):
            touched[building["RSN"]] = building
    total_units = 0
    for building in touched.values():
        try:
            total_units += int(float(building.get("CONFIRMED_UNITS") or 0))
        except ValueError:
            pass

    print("\nTrailing-year address match against registered rental buildings")
    print(f"  unique applications: {len(unique_applications):,}")
    print(f"  matched applications: {len(matched):,}"
          f" ({100 * len(matched) / len(unique_applications):.1f}%)")
    print(f"  distinct buildings touched: {len(touched):,}")
    print(f"  confirmed units in those buildings: {total_units:,}")

    # Classification recall against the City's approved rental demolition list.
    approvals = ckan_records(
        RENTAL_DEMOLITIONS["datastore"], limit=500
    )["records"]
    recent_approvals = [
        record for record in approvals
        if (record.get("City Council Approval Date") or "") >= "2024-01-01"
    ]
    historical_applications = aic_features(
        "SUBMIT_DATE >= DATE '2020-01-01'",
        "FOLDERRSN,FULL_ADDRESS,FOLDERDESCRIPTION,SUBMIT_DATE",
    )
    historical_index: dict[int, list[tuple[str, dict]]] = collections.defaultdict(list)
    for row in historical_applications:
        parsed = street_key(row["FULL_ADDRESS"] or "")
        if parsed:
            historical_index[parsed[0]].append((parsed[1], row))

    matched_folders: dict[int, dict] = {}
    approvals_with_any_match = 0
    approvals_with_prior_match = 0
    for approval in recent_approvals:
        parsed = street_key(approval.get("IBMS Address") or "")
        if not parsed:
            continue
        number, key = parsed
        found_any = False
        found_prior = False
        for street, row in historical_index.get(number, []):
            if street.split()[0] != key.split()[0]:
                continue
            found_any = True
            submitted = row.get("SUBMIT_DATE")
            if not submitted:
                continue
            submitted_date = dt.datetime.fromtimestamp(
                submitted / 1000, tz=dt.timezone.utc
            ).date().isoformat()
            if submitted_date <= approval["City Council Approval Date"]:
                matched_folders[row["FOLDERRSN"]] = row
                found_prior = True
        if found_any:
            approvals_with_any_match += 1
        if found_prior:
            approvals_with_prior_match += 1

    described = [
        row for row in matched_folders.values()
        if (row.get("FOLDERDESCRIPTION") or "").strip()
    ]
    both = [
        row for row in described
        if re.search(r"demoli", row["FOLDERDESCRIPTION"], re.I)
        and re.search(r"rental", row["FOLDERDESCRIPTION"], re.I)
    ]

    print("\nRecall against approved rental demolitions since 2024")
    print(f"  approvals: {len(recent_approvals):,}")
    print(f"  approvals with an AIC application at the same address:"
          f" {approvals_with_any_match:,}/{len(recent_approvals):,}"
          f" ({100 * approvals_with_any_match / len(recent_approvals):.1f}%)")
    print(f"  approvals with a prior AIC submission:"
          f" {approvals_with_prior_match:,}/{len(recent_approvals):,}"
          f" ({100 * approvals_with_prior_match / len(recent_approvals):.1f}%)")
    print(f"  distinct AIC folders matched: {len(matched_folders):,}")
    print(f"  with a project description: {len(described):,}")
    print(f"  description mentions both rental and demolition: {len(both):,}"
          f" ({100 * len(both) / len(described):.1f}% of described)")

    gaps: list[int] = []
    for approval in recent_approvals:
        parsed = street_key(approval.get("IBMS Address") or "")
        if not parsed:
            continue
        number, key = parsed
        dates = []
        for street, row in historical_index.get(number, []):
            if street.split()[0] != key.split()[0] or not row.get("SUBMIT_DATE"):
                continue
            submitted_date = dt.datetime.fromtimestamp(
                row["SUBMIT_DATE"] / 1000, tz=dt.timezone.utc
            ).date()
            if submitted_date.isoformat() <= approval["City Council Approval Date"]:
                dates.append(submitted_date)
        if dates:
            approved = dt.date.fromisoformat(approval["City Council Approval Date"])
            gaps.append((approved - min(dates)).days)
    if gaps:
        print(f"  median submission-to-approval gap: {statistics.median(gaps):.0f}"
              f" days (n={len(gaps)})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deep", action="store_true",
                        help="run the slower address-match and recall analysis")
    arguments = parser.parse_args()

    print(f"Demolition Watch — source verification")
    print(f"Checked {dt.datetime.now(tz=dt.timezone.utc):%Y-%m-%d %H:%M UTC}")
    print("Data: © City of Toronto, Open Government Licence – Toronto\n")
    try:
        check_development_applications()
        check_aic_layer()
        check_rentsafe()
        check_rental_demolitions()
        if arguments.deep:
            deep_analysis()
    except Exception as error:  # noqa: BLE001 - probe should explain failures
        print(f"\nProbe failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
