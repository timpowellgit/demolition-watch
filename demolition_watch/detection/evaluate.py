"""Temporal audit of the detection rules.

The Phase 0.1 benchmark measured recall using today's data, which can leak
information that did not exist when an application was filed. This recomputes
the level for each of the City's approved demolitions using only evidence that
existed by the approval date:

- permits issued or applied for on or before that date;
- rental registrations with a recorded year at or before that year;
- application descriptions and types as stored today (the one unavoidable
  assumption, because neither feed keeps description history).

Reports both numbers so the gap is visible rather than argued about.
"""

from __future__ import annotations

import collections

import psycopg

from demolition_watch.detection.signals import classify


def _evidence(conn: psycopg.Connection) -> dict:
    buildings: dict[int, list[tuple[str, int | None]]] = collections.defaultdict(list)
    with conn.cursor() as cursor:
        cursor.execute(
            "select pl.property_id, rb.source, "
            "nullif(rb.raw->>'YEAR_REGISTERED', '')::int "
            "from property_link pl join rental_building rb on rb.id = pl.entity_id "
            "where pl.entity_type = 'rental_building'"
        )
        for property_id, source, year in cursor.fetchall():
            buildings[property_id].append((source, year))

    permits: dict[int, list] = collections.defaultdict(list)
    with conn.cursor() as cursor:
        cursor.execute(
            "select pl.property_id, p.application_date, p.issued_date "
            "from property_link pl join permit p on p.id = pl.entity_id "
            "where pl.entity_type = 'permit'"
        )
        for property_id, applied, issued in cursor.fetchall():
            permits[property_id].append((applied, issued))

    return {"buildings": buildings, "permits": permits}


def evaluate(conn: psycopg.Connection) -> dict:
    evidence = _evidence(conn)

    with conn.cursor() as cursor:
        cursor.execute(
            "select id, approval_date from demolition_approval "
            "where approval_date is not null order by id"
        )
        approvals = cursor.fetchall()

    total = len(approvals)
    as_of_hits = 0
    current_hits = 0
    only_current = 0

    for approval_id, approval_date in approvals:
        with conn.cursor() as cursor:
            cursor.execute(
                "select distinct a.id, a.application_code, a.application_type, "
                "a.description "
                "from property_link pl "
                "join property_link apl on apl.property_id = pl.property_id "
                "     and apl.entity_type = 'application' "
                "join application a on a.id = apl.entity_id "
                "where pl.entity_type = 'demolition_approval' and pl.entity_id = %s "
                "and (a.submitted_at is null or a.submitted_at <= %s)",
                (approval_id, approval_date),
            )
            applications = cursor.fetchall()

        as_of_level = 0
        for application_id, code, application_type, description in applications:
            with conn.cursor() as cursor:
                cursor.execute(
                    "select property_id from property_link "
                    "where entity_type = 'application' and entity_id = %s",
                    (application_id,),
                )
                property_ids = [row[0] for row in cursor.fetchall()]

            rentsafe = False
            subsidized = False
            for property_id in property_ids:
                for source, year in evidence["buildings"].get(property_id, []):
                    if year is not None and year > approval_date.year:
                        continue
                    if source == "rentsafe":
                        rentsafe = True
                    elif source == "subsidized":
                        subsidized = True

            permit_count = 0
            for property_id in property_ids:
                for applied, issued in evidence["permits"].get(property_id, []):
                    first = applied or issued
                    if first is not None and first > approval_date:
                        continue
                    permit_count += 1

            level, _, _ = classify(
                application_code=code,
                description=description,
                rentsafe=rentsafe,
                subsidized=subsidized,
                permit_count=permit_count,
            )
            as_of_level = max(as_of_level, level)

        with conn.cursor() as cursor:
            cursor.execute(
                "select max(ca.evidence_level) "
                "from property_link pl "
                "join property_link apl on apl.property_id = pl.property_id "
                "     and apl.entity_type = 'application' "
                "join candidate_assessment ca on ca.application_id = apl.entity_id "
                "     and ca.is_current "
                "where pl.entity_type = 'demolition_approval' and pl.entity_id = %s",
                (approval_id,),
            )
            current_level = cursor.fetchone()[0] or 0

        as_of_hits += as_of_level >= 2
        current_hits += current_level >= 2
        only_current += current_level >= 2 and as_of_level < 2

    return {
        "approvals": total,
        "recall_as_of_approval": round(as_of_hits / total, 4) if total else 0.0,
        "recall_current_data": round(current_hits / total, 4) if total else 0.0,
        "only_detectable_with_later_data": only_current,
    }
