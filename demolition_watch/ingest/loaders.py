"""Turn raw snapshot rows into normalised database records.

Every loader is idempotent: running it twice against the same snapshot leaves
the same rows behind. Each row is loaded inside its own savepoint, so a bad
row is rolled back and recorded without poisoning the rest of the transaction
or aborting the run.
"""

from __future__ import annotations

import collections
import traceback

import psycopg
from psycopg.types.json import Jsonb

from demolition_watch.ingest import events
from demolition_watch.ingest.store import (
    PropertyStore,
    application_code,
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
    "application_code",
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


def _record_error(
    conn: psycopg.Connection, run_id: int, reference: str, error: Exception
) -> None:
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
    run_id: int | None = None,
    municipality: str = "toronto",
) -> int:
    """Insert or update an application, recording any observed change.

    The fresher source wins. A missing source row is never interpreted as a
    withdrawal: this function only writes what a source actually says.
    """
    with conn.cursor() as cursor:
        cursor.execute(
            "select id, source, status_source, "
            + ", ".join(APPLICATION_FIELDS)
            + " from application where application_number = %s",
            (application_number,),
        )
        existing = cursor.fetchone()

    if existing is None:
        columns = [
            "application_number", "source", "status_source", "municipality",
            *APPLICATION_FIELDS,
        ]
        values = [
            application_number,
            source,
            source if fields.get("status") else None,
            municipality,
            *(fields.get(name) for name in APPLICATION_FIELDS),
        ]
        placeholders = ", ".join(["%s"] * len(columns))
        with conn.cursor() as cursor:
            cursor.execute(
                f"insert into application ({', '.join(columns)}) "
                f"values ({placeholders}) returning id",
                values,
            )
            application_id = cursor.fetchone()[0]
        events.record_event(
            conn,
            application_id=application_id,
            run_id=run_id,
            event_type="application_first_seen",
            source=source,
            new_value={"status": fields.get("status"), "source": source},
        )
        return application_id

    existing_row = dict(
        zip(("id", "source", "status_source", *APPLICATION_FIELDS), existing)
    )
    existing_priority = _priority(existing_row["source"])
    incoming_priority = _priority(source)

    updates: dict[str, tuple[object, object]] = {}
    for name in APPLICATION_FIELDS:
        incoming = fields.get(name)
        if incoming is None:
            continue
        current = existing_row.get(name)
        if current is None or incoming_priority >= existing_priority:
            if current != incoming:
                updates[name] = (current, incoming)

    new_source = _merged_source(existing_row["source"], source)
    assignments = ["source = %s", "last_seen_at = now()", "updated_at = now()"]
    values: list[object] = [new_source]
    for name, (_, incoming) in updates.items():
        assignments.append(f"{name} = %s")
        values.append(incoming)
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

    events.record_field_changes(
        conn,
        application_id=int(existing_row["id"]),
        run_id=run_id,
        source=source,
        changes=updates,
    )
    return int(existing_row["id"])


def _link_application(
    conn: psycopg.Connection,
    store: PropertyStore,
    application_id: int,
    property_ids: list[int],
    *,
    source: str,
    run_id: int | None,
) -> None:
    new_links = store.link("application", application_id, property_ids, source=source)
    if new_links:
        events.record_event(
            conn,
            application_id=application_id,
            run_id=run_id,
            event_type="properties_linked",
            source=source,
            new_value=new_links,
        )


# ---------------------------------------------------------------- applications


def _load_aic_folder(
    conn: psycopg.Connection,
    store: PropertyStore,
    number: str,
    group: list[dict],
    run_id: int | None,
) -> None:
    first = group[0]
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
            "application_code": application_code(number),
        },
        run_id=run_id,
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
    _link_application(
        conn, store, application_id, property_ids, source="aic", run_id=run_id
    )


def load_aic(conn: psycopg.Connection, rows: list[dict], run_id: int) -> int:
    store = PropertyStore(conn)
    grouped: dict[str, list[dict]] = collections.OrderedDict()
    for row in rows:
        number = normalise_application_number(row.get("APPLICATION_NUMBER"))
        if number is None:
            _record_error(
                conn, run_id, str(row.get("FOLDERRSN")), ValueError("missing application number")
            )
            continue
        grouped.setdefault(number, []).append(row)

    written = 0
    for number, group in grouped.items():
        try:
            with conn.transaction():
                _load_aic_folder(conn, store, number, group, run_id)
            written += 1
        except Exception as error:  # noqa: BLE001 - recorded, not swallowed
            store.reset_cache()
            _record_error(conn, run_id, number, error)
    return written


def _load_csv_application(
    conn: psycopg.Connection,
    store: PropertyStore,
    number: str,
    group: list[dict],
    run_id: int | None,
) -> None:
    first = group[0]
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
            "application_code": application_code(number),
        },
        run_id=run_id,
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
    _link_application(
        conn, store, application_id, property_ids, source="csv", run_id=run_id
    )


def load_development_applications(
    conn: psycopg.Connection, rows: list[dict], run_id: int
) -> int:
    store = PropertyStore(conn)
    grouped: dict[str, list[dict]] = collections.OrderedDict()
    for row in rows:
        number = normalise_application_number(row.get("APPLICATION#"))
        if number is None:
            _record_error(
                conn, run_id, str(row.get("_id")), ValueError("missing application number")
            )
            continue
        grouped.setdefault(number, []).append(row)

    written = 0
    for number, group in grouped.items():
        try:
            with conn.transaction():
                _load_csv_application(conn, store, number, group, run_id)
            written += 1
        except Exception as error:  # noqa: BLE001
            store.reset_cache()
            _record_error(conn, run_id, number, error)
    return written


# ------------------------------------------------------------ rental buildings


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
        external_id = clean(row.get("RSN")) or "?"
        address = clean(row.get("SITE_ADDRESS"))
        if not address or external_id == "?":
            _record_error(conn, run_id, external_id, ValueError("missing RSN or address"))
            continue
        try:
            with conn.transaction():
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
                store.link(
                    "rental_building", building_id, store.resolve(address), source="rentsafe"
                )
            written += 1
        except Exception as error:  # noqa: BLE001
            store.reset_cache()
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
            with conn.transaction():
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
                store.link(
                    "rental_building",
                    building_id,
                    store.resolve(address),
                    source="subsidized",
                )
            written += 1
        except Exception as error:  # noqa: BLE001
            store.reset_cache()
            _record_error(conn, run_id, external_id, error)
    return written


# --------------------------------------------------------------------- permits


def _permit_hash(row: dict) -> str:
    return record_hash(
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
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        "insert into permit "
                        "(record_hash, street_number, street_name, full_address, "
                        " application_date, issued_date, units_lost, units_created, "
                        " current_use, structure_type, description, work, status, raw) "
                        "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                        "on conflict (record_hash) do update "
                        "set record_hash = excluded.record_hash returning id",
                        (
                            _permit_hash(row),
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
                store.link("permit", permit_id, store.resolve(address), source="permits")
            written += 1
        except Exception as error:  # noqa: BLE001
            store.reset_cache()
            _record_error(conn, run_id, address, error)
    return written


# ------------------------------------------------------------------- approvals


def load_rental_demolition_approvals(
    conn: psycopg.Connection, rows: list[dict], run_id: int
) -> int:
    store = PropertyStore(conn)
    written = 0
    for row in rows:
        external_id = clean(row.get("_id"))
        address = clean(row.get("IBMS Address"))
        if not external_id or not address:
            _record_error(conn, run_id, external_id or "?", ValueError("missing id or address"))
            continue
        try:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        "insert into demolition_approval "
                        "(external_id, ibms_address, rental_address, rh_file_number, "
                        " approval_date, ward, staff_report_url, amending_staff_report_url, "
                        " approval_type, units_demolished, units_demolished_affordable, "
                        " units_demolished_mid_range, units_demolished_high_end, "
                        " units_replaced, units_replaced_affordable, units_replaced_mid_range, "
                        " units_replaced_high_end, demolition_permit_issued, "
                        " second_demolition_permit_issued, units_subject_to_permit, raw, "
                        " first_seen_run_id) "
                        "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                        "        %s, %s, %s, %s, %s, %s, %s, %s, %s) "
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
                        "raw = excluded.raw, "
                        "first_seen_run_id = coalesce("
                        "demolition_approval.first_seen_run_id, excluded.first_seen_run_id), "
                        "updated_at = now() "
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
                            run_id,
                        ),
                    )
                    approval_id = cursor.fetchone()[0]
                property_ids: list[int] = []
                for text in (address, clean(row.get("Address of Existing Rental Building"))):
                    for property_id in store.resolve(
                        text, ward_name=clean(row.get("(Post 2018) Ward"))
                    ):
                        if property_id not in property_ids:
                            property_ids.append(property_id)
                store.link(
                    "demolition_approval", approval_id, property_ids, source="register"
                )
            written += 1
        except Exception as error:  # noqa: BLE001
            store.reset_cache()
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


def load_municipal_applications(
    conn: psycopg.Connection, rows: list[dict], run_id: int
) -> int:
    """Load normalised records from another municipality's feed."""
    store = PropertyStore(conn)
    written = 0
    for record in rows:
        city = record["municipality"]
        try:
            with conn.transaction():
                application_id = merge_application(
                    conn,
                    application_number=record["key"],
                    source=city,
                    municipality=city,
                    fields={
                        "folder_rsn": to_int(record.get("folder_rsn")),
                        "application_type": record.get("application_type"),
                        "application_code": record.get("application_code"),
                        "status": record.get("status"),
                        "submitted_at": to_date(record.get("submitted_at")),
                        "description": record.get("description"),
                        "ward_name": record.get("ward_name"),
                        "aic_url": record.get("aic_url"),
                    },
                    run_id=run_id,
                )
                property_ids = store.resolve(
                    record["address"],
                    latitude=record.get("latitude"),
                    longitude=record.get("longitude"),
                    ward_name=record.get("ward_name"),
                    municipality=city,
                )
                _link_application(
                    conn, store, application_id, property_ids, source=city, run_id=run_id
                )
            written += 1
        except Exception as error:  # noqa: BLE001
            store.reset_cache()
            _record_error(conn, run_id, record.get("key", "?"), error)
    return written
