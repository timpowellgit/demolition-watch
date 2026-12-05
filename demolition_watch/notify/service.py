"""Decide who to tell, and say it carefully.

One message per material change per subscriber. The wording always names the
evidence level, and never describes an application as an approval or a notice.
"""

from __future__ import annotations

import datetime

import psycopg
from psycopg.rows import dict_row

from demolition_watch import config
from demolition_watch.notify import mailer

WATCHED_EVENTS = {
    "application_first_seen": "new_application",
    "status_changed": "application_update",
    "description_changed": "application_update",
}

LEVEL_SENTENCE = {
    1: "A development application has been filed at this address. This is not an "
    "approval, an eviction notice, or an obligation to leave.",
    2: "This address has been flagged as a possible rental displacement. The flag "
    "is unverified. It is not an approval, an eviction notice, or an obligation to leave.",
    3: "A City document confirms a proposal to demolish rental units here. It is "
    "still not an eviction notice and does not mean you have to move.",
}


def _connect() -> psycopg.Connection:
    return psycopg.connect(
        config.APP_DATABASE_URL or config.DATABASE_URL, row_factory=dict_row
    )


def _subscribers(conn: psycopg.Connection) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            select s.id, s.email, s.property_id, s.unsubscribe_token,
                   p.display_address,
                   (select max(n.sent_at) from notification n
                     where n.subscriber_id = s.id) as last_notified
            from subscriber s
            join property p on p.id = s.property_id
            where s.confirmed_at is not null and s.unsubscribed_at is null
            """
        )
        return cursor.fetchall()


def _application_events(conn: psycopg.Connection, property_id: int, since) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            select e.id as event_id, e.event_type, e.old_value, e.new_value,
                   e.detected_at, a.id as application_id, a.application_number
            from application_event e
            join application a on a.id = e.application_id
            join property_link pl
                   on pl.entity_type = 'application' and pl.entity_id = a.id
            where pl.property_id = %s and e.detected_at > %s
              and e.event_type = any(%s)
            order by e.detected_at
            """,
            (property_id, since, list(WATCHED_EVENTS)),
        )
        return cursor.fetchall()


def _verified_proposals(conn: psycopg.Connection, property_id: int, since) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            select ca.id as assessment_id, ca.reason, ca.assessed_at,
                   a.id as application_id, a.application_number
            from candidate_assessment ca
            join application a on a.id = ca.application_id
            join property_link pl
                   on pl.entity_type = 'application' and pl.entity_id = a.id
            where pl.property_id = %s and ca.evidence_level = 3
              and ca.is_current and ca.assessed_at > %s
            order by ca.assessed_at
            """,
            (property_id, since),
        )
        return cursor.fetchall()


def _message(kind: str, subscriber: dict, row: dict) -> tuple[str, str, str]:
    address = subscriber["display_address"]
    number = row.get("application_number") or "application"
    link = f"{config.SITE_URL}/property/{subscriber['property_id']}"
    unsubscribe = f"{config.SITE_URL}/unsubscribe?token={subscriber['unsubscribe_token']}"

    if kind == "verified_proposal":
        level = 3
        subject = f"Verified proposal: rental demolition at {address}"
        body = (
            f"{LEVEL_SENTENCE[3]}\n\n"
            f"{row['reason']}\n\n"
            f"Read the record and its sources: {link}\n\n"
        )
    elif kind == "new_application":
        level = 1
        subject = f"New development application at {address}"
        body = (
            f"{LEVEL_SENTENCE[1]}\n\n"
            f"Application {number} was filed at {address}.\n\n"
            f"Details: {link}\n\n"
        )
    else:
        level = 2
        subject = f"Update to application {number} at {address}"
        change = ""
        if row.get("old_value") is not None and row.get("new_value") is not None:
            change = f"\nIt changed from “{row['old_value']}” to “{row['new_value']}”.\n"
        body = (
            f"{LEVEL_SENTENCE[2]}\n\n"
            f"Application {number} at {address} changed.{change}\n"
            f"Details: {link}\n\n"
        )

    body += (
        "You are receiving this because you confirmed an alert for this address.\n"
        f"Unsubscribe: {unsubscribe}\n\n"
        "Demolition Watch is an independent project, not the City of Toronto.\n"
    )
    return subject, body, LEVEL_SENTENCE[level]


def dispatch(
    conn: psycopg.Connection,
    *,
    send: bool = True,
    commit: bool = True,
    limit: int = 200,
) -> list[dict]:
    """Queue and optionally send pending notifications. Idempotent."""
    horizon = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=30)
    created: list[dict] = []

    for subscriber in _subscribers(conn):
        since = subscriber["last_notified"] or horizon
        pending: list[tuple[str, dict]] = []
        for row in _application_events(conn, subscriber["property_id"], since):
            pending.append((WATCHED_EVENTS[row["event_type"]], row))
        for row in _verified_proposals(conn, subscriber["property_id"], since):
            pending.append(("verified_proposal", row))

        for kind, row in pending:
            dedupe = ":".join(
                str(part)
                for part in (
                    subscriber["id"],
                    kind,
                    row.get("event_id") or row.get("assessment_id"),
                )
            )
            subject, body, level_sentence = _message(kind, subscriber, row)
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    "insert into notification "
                    "(subscriber_id, application_id, kind, subject, body, dedupe_key) "
                    "values (%s, %s, %s, %s, %s, %s) "
                    "on conflict (dedupe_key) do nothing returning id",
                    (
                        subscriber["id"],
                        row.get("application_id"),
                        kind,
                        subject,
                        body,
                        dedupe,
                    ),
                )
                inserted = cursor.fetchone()
            if inserted is None:
                continue
            if send:
                mailer.send(subscriber["email"], subject, body)
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute(
                        "update notification set sent_at = now() where id = %s",
                        (inserted["id"],),
                    )
            created.append(
                {
                    "id": inserted["id"],
                    "to": subscriber["email"],
                    "kind": kind,
                    "subject": subject,
                    "level_sentence": level_sentence,
                }
            )
            if len(created) >= limit:
                break

    if commit:
        conn.commit()
    return created


def recent_feed(conn: psycopg.Connection, limit: int = 50) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            select ca.evidence_level, ca.reason, ca.assessed_at,
                   a.application_number, p.id as property_id, p.display_address
            from candidate_assessment ca
            join application a on a.id = ca.application_id
            left join property_link pl
                   on pl.entity_type = 'application' and pl.entity_id = a.id
                  and pl.is_primary
            left join property p on p.id = pl.property_id
            where ca.is_current and ca.evidence_level >= 2
            order by ca.assessed_at desc
            limit %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    conn.rollback()
    return rows
