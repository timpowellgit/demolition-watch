"""Turn raw snapshot rows into normalised database records.

Every loader is idempotent: running it twice against the same snapshot leaves
the same rows behind. Failures are recorded per row and do not abort the run.
"""

from __future__ import annotations

import collections
import traceback

import psycopg
from psycopg.types.json import Jsonb

from demolition_watch.ingest.store import (
    PropertyStore,
    clean,
    normalise_application_number,
    record_hash,
    to_date,
    to_float,
    to_int,
)

SOURCE_PRIORITY = {"csv": 1, "aic": 2}

APPLICATION_FIELDS = (
    "folder_rsn",
    "application_type",
    "folder_type",
    "status",
    "submitted_at",
    "description",
    "ward_number",
    "ward_name",
    "aic_url",
    "parent_folder_number",
)


def _priority(source: str | None) -> int:
    return max(
        (SOURCE_PRIORITY.get(part, 0) for part in (source or "").split("+")),
        default=0,
    )


def _merged_source(existing: str | None, incoming: str) -> str:
    parts = {part for part in (existing or "").split("+") if part}
    parts.add(incoming)
    return "+".join(sorted(parts))


def _record_error(conn: psycopg.Connection, run_id: int, reference: str, error: Exception) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            "insert into ingestion_error (run_id, row_reference, detail) "
            "values (%s, %s, %s)",
            (run_id, reference, traceback.format_exception_only(error)[-1].strip()),
        )


def merge_application(
    conn: psycopg.Connection,
    *,
    application_number: str,
    source: str,
    fields: dict,
) -> int:
    """Insert or update an application, letting the fresher source win."""
    with conn.cursor() as cursor:
        cursor.execute(
            "select id, source, status_source, "
            + ", ".join(APPLICATION_FIELDS)
            + " from application where application_number = %s",
            (application_number,),
        )
        existing = cursor.fetchone()

    if existing is None:
        columns = ["application_number", "source", "status_source", *APPLICATION_FIELDS]
        values = [
            application_number,
            source,
            source if fields.get("status") else None,
            *(fields.get(name) for name in APPLICATION_FIELDS),
        ]
        placeholders = ", ".join(["%s"] * len(columns))
        with conn.cursor() as cursor:
            cursor.execute(
                f"insert into application ({', '.join(columns)}) "
                f"values ({placeholders}) returning id",
                values,
            )
            return cursor.fetchone()[0]

    existing_row = dict(zip(("id", "source", "status_source", *APPLICATION_FIELDS), existing))
    existing_priority = _priority(existing_row["source"])
    incoming_priority = _priority(source)

    updates: dict[str, object] = {}
    for name in APPLICATION_FIELDS:
        incoming = fields.get(name)
        if incoming is None:
            continue
        if existing_row.get(name) is None or incoming_priority >= existing_priority:
            if existing_row.get(name) != incoming:
                updates[name] = incoming

    new_source = _merged_source(existing_row["source"], source)
    assignments = ["source = %s", "last_seen_at = now()", "updated_at = now()"]
    values: list[object] = [new_source]
    for name, value in updates.items():
        assignments.append(f"{name} = %s")
        values.append(value)
    if "status" in updates:
        assignments.append("status_source = %s")
        values.append(source)
    elif existing_row.get("status_source") is None and existing_row.get("status") is not None:
        assignments.append("status_source = %s")
        values.append("aic" if "aic" in existing_row["source"] else existing_row["source"])
    values.append(existing_row["id"])
    with conn.cursor() as cursor:
        cursor.execute(
            f"update application set {', '.join(assignments)} where id = %s", values
        )
    return int(existing_row["id"])


def load_aic(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    grouped: dict[str, list[dict]] = collections.OrderedDict()
    for row in rows:
        number = normalise_application_number(row.get("APPLICATION_NUMBER"))
        if number is None:
            _record_error(conn, run_id, str(row.get("FOLDERRSN")), ValueError("missing application number"))
            continue
        grouped.setdefault(number, []).append(row)

    written = 0
    for number, group in grouped.items():
        first = group[0]
        try:
            application_id = merge_application(
                conn,
                application_number=number,
                source="aic",
                fields={
                    "folder_rsn": to_int(first.get("FOLDERRSN")),
                    "application_type": clean(first.get("APPLICATION_TYPE")),
                    "folder_type": clean(first.get("FOLDERTYPE_DESC")),
                    "status": clean(first.get("STATUS_DESC")),
                    "submitted_at": to_date(first.get("SUBMIT_DATE")),
                    "description": clean(first.get("FOLDERDESCRIPTION")),
                    "ward_name": clean(first.get("WARD_NAME")),
                    "aic_url": clean(first.get("AIC_URL")),
                },
            )
            property_ids: list[int] = []
            for row in group:
                for property_id in store.resolve(
                    row.get("FULL_ADDRESS"),
                    latitude=to_float(row.get("LATITUDE")),
                    longitude=to_float(row.get("LONGITUDE")),
                    ward_name=clean(row.get("WARD_NAME")),
                ):
                    if property_id not in property_ids:
                        property_ids.append(property_id)
            store.link("application", application_id, property_ids, source="aic")
            written += 1
        except Exception as error:  # noqa: BLE001 - recorded, not swallowed
            _record_error(conn, run_id, number, error)
    return written


def load_development_applications(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    grouped: dict[str, list[dict]] = collections.OrderedDict()
    for row in rows:
        number = normalise_application_number(row.get("APPLICATION#"))
        if number is None:
            _record_error(conn, run_id, str(row.get("_id")), ValueError("missing application number"))
            continue
        grouped.setdefault(number, []).append(row)

    written = 0
    for number, group in grouped.items():
        first = group[0]
        try:
            application_id = merge_application(
                conn,
                application_number=number,
                source="csv",
                fields={
                    "folder_rsn": to_int(first.get("FOLDERRSN")),
                    "application_type": clean(first.get("APPLICATION_TYPE")),
                    "status": clean(first.get("STATUS")),
                    "submitted_at": to_date(first.get("DATE_SUBMITTED")),
                    "description": clean(first.get("DESCRIPTION")),
                    "ward_number": to_int(first.get("WARD_NUMBER")),
                    "ward_name": clean(first.get("WARD_NAME")),
                    "aic_url": clean(first.get("APPLICATION_URL")),
                    "parent_folder_number": clean(first.get("PARENT_FOLDER_NUMBER")),
                },
            )
            property_ids: list[int] = []
            for row in group:
                address = " ".join(
                    part
                    for part in (
                        clean(row.get("STREET_NUM")),
                        clean(row.get("STREET_NAME")),
                        clean(row.get("STREET_TYPE")),
                        clean(row.get("STREET_DIRECTION")),
                    )
                    if part
                )
                for property_id in store.resolve(address, ward_name=clean(row.get("WARD_NAME"))):
                    if property_id not in property_ids:
                        property_ids.append(property_id)
            store.link("application", application_id, property_ids, source="csv")
            written += 1
        except Exception as error:  # noqa: BLE001
            _record_error(conn, run_id, number, error)
    return written


def _upsert_rental_building(conn: psycopg.Connection, source: str, record: dict) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "insert into rental_building "
            "(source, external_id, site_address, units, storeys, year_built, ward, "
            " provider_name, raw) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "on conflict (source, external_id) do update set "
            "site_address = excluded.site_address, "
            "units = coalesce(excluded.units, rental_building.units), "
            "storeys = coalesce(excluded.storeys, rental_building.storeys), "
            "year_built = coalesce(excluded.year_built, rental_building.year_built), "
            "ward = coalesce(excluded.ward, rental_building.ward), "
            "provider_name = coalesce(excluded.provider_name, rental_building.provider_name), "
            "raw = excluded.raw, "
            "last_seen_at = now() "
            "returning id",
            (
                source,
                record["external_id"],
                record["site_address"],
                record["units"],
                record["storeys"],
                record["year_built"],
                record["ward"],
                record["provider_name"],
                Jsonb(record["raw"]),
            ),
        )
        return cursor.fetchone()[0]


def load_rentsafe(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    written = 0
    for row in rows:
        external_id = clean(row.get("RSN"))
        address = clean(row.get("SITE_ADDRESS"))
        if not external_id or not address:
            _record_error(conn, run_id, external_id or "?", ValueError("missing RSN or address"))
            continue
        try:
            building_id = _upsert_rental_building(
                conn,
                "rentsafe",
                {
                    "external_id": external_id,
                    "site_address": address.upper(),
                    "units": to_int(row.get("CONFIRMED_UNITS")),
                    "storeys": to_int(row.get("CONFIRMED_STOREYS")),
                    "year_built": to_int(row.get("YEAR_BUILT")),
                    "ward": clean(row.get("WARD")),
                    "provider_name": clean(row.get("PROP_MANAGEMENT_COMPANY_NAME")),
                    "raw": row,
                },
            )
            property_ids = store.resolve(address)
            store.link("rental_building", building_id, property_ids, source="rentsafe")
            written += 1
        except Exception as error:  # noqa: BLE001
            _record_error(conn, run_id, external_id, error)
    return written


def load_subsidized(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    bedroom_fields = (
        "Room",
        "Bachelor",
        "One Bedroom",
        "Two Bedroom",
        "Three Bedroom",
        "Four Bedroom",
        "Five Bedroom",
        "Six Bedroom",
    )
    written = 0
    for row in rows:
        external_id = clean(row.get("_id"))
        number = clean(row.get("Building Street Number"))
        street = clean(row.get("Building Address"))
        if not external_id or not number or not street:
            _record_error(conn, run_id, external_id or "?", ValueError("missing address"))
            continue
        address = f"{number} {street}"
        counts = [to_int(row.get(field)) for field in bedroom_fields]
        total = sum(count for count in counts if count) or None
        try:
            building_id = _upsert_rental_building(
                conn,
                "subsidized",
                {
                    "external_id": external_id,
                    "site_address": address.upper(),
                    "units": total,
                    "storeys": None,
                    "year_built": None,
                    "ward": clean(row.get("Ward")),
                    "provider_name": clean(row.get("Provider Name")),
                    "raw": row,
                },
            )
            property_ids = store.resolve(address)
            store.link("rental_building", building_id, property_ids, source="subsidized")
            written += 1
        except Exception as error:  # noqa: BLE001
            _record_error(conn, run_id, external_id, error)
    return written


def load_permits(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    written = 0
    for row in rows:
        address = " ".join(
            part
            for part in (
                clean(row.get("STREET_NUM")),
                clean(row.get("STREET_NAME")),
                clean(row.get("STREET_TYPE")),
                clean(row.get("STREET_DIRECTION")),
            )
            if part
        )
        if not address:
            _record_error(conn, run_id, str(row.get("_id")), ValueError("missing address"))
            continue
        try:
            digest = record_hash(
                row.get("STREET_NUM"),
                row.get("STREET_NAME"),
                row.get("STREET_TYPE"),
                row.get("STREET_DIRECTION"),
                row.get("APPLICATION_DATE"),
                row.get("ISSUED_DATE"),
                row.get("DWELLING_UNITS_LOST"),
                row.get("DWELLING_UNITS_CREATED"),
                row.get("STRUCTURE_TYPE"),
                row.get("WORK"),
                row.get("STATUS"),
                row.get("DESCRIPTION"),
            )
            with conn.cursor() as cursor:
                cursor.execute(
                    "insert into permit "
                    "(record_hash, street_number, street_name, full_address, "
                    " application_date, issued_date, units_lost, units_created, "
                    " current_use, structure_type, description, work, status, raw) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "on conflict (record_hash) do update set record_hash = excluded.record_hash "
                    "returning id",
                    (
                        digest,
                        to_int(row.get("STREET_NUM")),
                        clean(row.get("STREET_NAME")),
                        address.upper(),
                        to_date(row.get("APPLICATION_DATE")),
                        to_date(row.get("ISSUED_DATE")),
                        to_int(row.get("DWELLING_UNITS_LOST")),
                        to_int(row.get("DWELLING_UNITS_CREATED")),
                        clean(row.get("CURRENT_USE")),
                        clean(row.get("STRUCTURE_TYPE")),
                        clean(row.get("DESCRIPTION")),
                        clean(row.get("WORK")),
                        clean(row.get("STATUS")),
                        Jsonb(row),
                    ),
                )
                permit_id = cursor.fetchone()[0]
            property_ids = store.resolve(address)
            store.link("permit", permit_id, property_ids, source="permits")
            written += 1
        except Exception as error:  # noqa: BLE001
            _record_error(conn, run_id, address, error)
    return written


def load_rental_demolition_approvals(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    written = 0
    for row in rows:
        external_id = clean(row.get("_id"))
        address = clean(row.get("IBMS Address"))
        if not external_id or not address:
            _record_error(conn, run_id, external_id or "?", ValueError("missing id or address"))
            continue
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "insert into demolition_approval "
                    "(external_id, ibms_address, rental_address, rh_file_number, "
                    " approval_date, ward, staff_report_url, amending_staff_report_url, "
                    " approval_type, units_demolished, units_demolished_affordable, "
                    " units_demolished_mid_range, units_demolished_high_end, "
                    " units_replaced, units_replaced_affordable, units_replaced_mid_range, "
                    " units_replaced_high_end, demolition_permit_issued, "
                    " second_demolition_permit_issued, units_subject_to_permit, raw) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    "        %s, %s, %s, %s, %s, %s, %s, %s) "
                    "on conflict (external_id) do update set "
                    "ibms_address = excluded.ibms_address, "
                    "rental_address = excluded.rental_address, "
                    "rh_file_number = excluded.rh_file_number, "
                    "approval_date = excluded.approval_date, "
                    "ward = excluded.ward, "
                    "staff_report_url = excluded.staff_report_url, "
                    "amending_staff_report_url = excluded.amending_staff_report_url, "
                    "approval_type = excluded.approval_type, "
                    "units_demolished = excluded.units_demolished, "
                    "units_demolished_affordable = excluded.units_demolished_affordable, "
                    "units_demolished_mid_range = excluded.units_demolished_mid_range, "
                    "units_demolished_high_end = excluded.units_demolished_high_end, "
                    "units_replaced = excluded.units_replaced, "
                    "units_replaced_affordable = excluded.units_replaced_affordable, "
                    "units_replaced_mid_range = excluded.units_replaced_mid_range, "
                    "units_replaced_high_end = excluded.units_replaced_high_end, "
                    "demolition_permit_issued = excluded.demolition_permit_issued, "
                    "second_demolition_permit_issued = excluded.second_demolition_permit_issued, "
                    "units_subject_to_permit = excluded.units_subject_to_permit, "
                    "raw = excluded.raw, updated_at = now() "
                    "returning id",
                    (
                        external_id,
                        address,
                        clean(row.get("Address of Existing Rental Building")),
                        clean(row.get("RH File Number")),
                        to_date(row.get("City Council Approval Date")),
                        clean(row.get("(Post 2018) Ward")),
                        clean(row.get("Link to Staff Report")),
                        clean(row.get("Amending Application Staff Report Link")),
                        clean(row.get("Type")),
                        to_int(row.get("Total Rental Homes for Demolition")),
                        to_int(row.get("Affordable Rental Homes for Demolition")),
                        to_int(row.get("Mid-Range Rental Homes for Demolition")),
                        to_int(row.get("High-End Rental Homes for Demolition")),
                        to_int(row.get("Total Rental Homes Replaced")),
                        to_int(row.get("Affordable Rental Homes Replaced")),
                        to_int(row.get("Mid-Range Rental Homes Replaced")),
                        to_int(row.get("High-End Rental Homes Replaced")),
                        to_date(row.get("Date the Rental Demolition Permit was Issued")),
                        to_date(row.get("Date the 2nd Rental Demolition Permit was Issued")),
                        to_int(row.get("Rental Homes Subject to Rental Demolition Permit(s)")),
                        Jsonb(row),
                    ),
                )
                approval_id = cursor.fetchone()[0]
            property_ids: list[int] = []
            for text in (address, clean(row.get("Address of Existing Rental Building"))):
                for property_id in store.resolve(text, ward_name=clean(row.get("(Post 2018) Ward"))):
                    if property_id not in property_ids:
                        property_ids.append(property_id)
            store.link("demolition_approval", approval_id, property_ids, source="register")
            written += 1
        except Exception as error:  # noqa: BLE001
            _record_error(conn, run_id, external_id, error)
    return written


LOADERS = {
    "aic_applications": load_aic,
    "development_applications": load_development_applications,
    "rentsafe_buildings": load_rentsafe,
    "multi_unit_permits": load_permits,
    "rental_demolition_approvals": load_rental_demolition_approvals,
    "subsidized_housing": load_subsidized,
}
