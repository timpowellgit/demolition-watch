"""Record observed changes as append-only application events."""

from __future__ import annotations

import datetime
import decimal

import psycopg
from psycopg.types.json import Jsonb

# Which application fields produce an event, and what the event is called.
FIELD_EVENTS = {
    "status": "status_changed",
    "description": "description_changed",
    "application_type": "type_changed",
    "submitted_at": "submitted_date_changed",
    "ward_name": "ward_changed",
    "ward_number": "ward_changed",
    "folder_rsn": "folder_changed",
    "parent_folder_number": "parent_folder_changed",
}

MAX_STORED_TEXT = 4000


def jsonable(value: object) -> object:
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, str) and len(value) > MAX_STORED_TEXT:
        return value[:MAX_STORED_TEXT]
    return value


def record_event(
    conn: psycopg.Connection,
    *,
    application_id: int,
    run_id: int | None,
    event_type: str,
    source: str,
    field: str | None = None,
    old_value: object = None,
    new_value: object = None,
) -> None:
    """Insert one event. Repeating the same event in the same run is a no-op."""
    with conn.cursor() as cursor:
        cursor.execute(
            "insert into application_event "
            "(application_id, run_id, event_type, field, old_value, new_value, source) "
            "values (%s, %s, %s, %s, %s, %s, %s) "
            "on conflict (application_id, event_type, run_id) do nothing",
            (
                application_id,
                run_id,
                event_type,
                field,
                Jsonb(jsonable(old_value)),
                Jsonb(jsonable(new_value)),
                source,
            ),
        )


def record_field_changes(
    conn: psycopg.Connection,
    *,
    application_id: int,
    run_id: int | None,
    source: str,
    changes: dict[str, tuple[object, object]],
) -> None:
    for field, (old, new) in changes.items():
        event_type = FIELD_EVENTS.get(field)
        if event_type is None:
            continue
        record_event(
            conn,
            application_id=application_id,
            run_id=run_id,
            event_type=event_type,
            source=source,
            field=field,
            old_value=old,
            new_value=new,
        )
