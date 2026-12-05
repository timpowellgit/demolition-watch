"""Assess every application and keep a ranked review queue."""

from __future__ import annotations

import collections
import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

from demolition_watch.detection.signals import classify


def _load_evidence(conn: psycopg.Connection) -> dict:
    app_properties: dict[int, list[int]] = collections.defaultdict(list)
    with conn.cursor() as cursor:
        cursor.execute(
            "select entity_id, property_id from property_link "
            "where entity_type = 'application' order by is_primary desc"
        )
        for application_id, property_id in cursor.fetchall():
            app_properties[application_id].append(property_id)

    buildings: dict[int, list[tuple[str, int]]] = collections.defaultdict(list)
    with conn.cursor() as cursor:
        cursor.execute(
            "select rb.source, rb.id, pl.property_id "
            "from property_link pl "
            "join rental_building rb on rb.id = pl.entity_id "
            "where pl.entity_type = 'rental_building'"
        )
        for source, building_id, property_id in cursor.fetchall():
            buildings[property_id].append((source, building_id))

    permits: dict[int, list[int]] = collections.defaultdict(list)
    with conn.cursor() as cursor:
        cursor.execute(
            "select property_id, entity_id from property_link "
            "where entity_type = 'permit'"
        )
        for property_id, permit_id in cursor.fetchall():
            permits[property_id].append(permit_id)

    return {
        "app_properties": app_properties,
        "buildings": buildings,
        "permits": permits,
    }


def _assess_one(
    application: tuple,
    evidence: dict,
) -> tuple[int, dict, str, str, dict]:
    (
        application_id,
        number,
        application_code,
        application_type,
        description,
        submitted_at,
        ward,
        url,
    ) = application
    properties = evidence["app_properties"].get(application_id, [])

    rental_buildings: list[tuple[str, int]] = []
    permit_ids: list[int] = []
    for property_id in properties:
        rental_buildings.extend(evidence["buildings"].get(property_id, []))
    for property_id in properties:
        permit_ids.extend(evidence["permits"].get(property_id, []))

    rentsafe = any(source == "rentsafe" for source, _ in rental_buildings)
    subsidized = any(source == "subsidized" for source, _ in rental_buildings)

    level, signals, reason = classify(
        application_code=application_code,
        description=description,
        rentsafe=rentsafe,
        subsidized=subsidized,
        permit_count=len(permit_ids),
    )

    source_refs = {
        "application": {"number": number, "url": url},
        "application_type": application_type,
        "application_code": application_code,
        "rental_building_ids": [building_id for _, building_id in rental_buildings],
        "permit_ids": permit_ids[:20],
    }
    payload = json.dumps(
        {
            "application_type": application_type,
            "application_code": application_code,
            "description": description,
            "signals": signals,
        },
        sort_keys=True,
    )
    input_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return level, signals, reason, input_hash, source_refs


def assess(
    conn: psycopg.Connection,
    *,
    limit: int | None = None,
    application_ids: list[int] | None = None,
    commit: bool = True,
) -> dict:
    """Recompute assessments; write only where the inputs changed."""
    evidence = _load_evidence(conn)

    with conn.cursor() as cursor:
        sql = (
            "select id, application_number, application_code, application_type, description, "
            "submitted_at, ward_name, aic_url from application"
        )
        params: list = []
        if application_ids is not None:
            sql += " where id = any(%s)"
            params.append(application_ids)
        sql += " order by id"
        if limit:
            sql += f" limit {int(limit)}"
        cursor.execute(sql, params)
        applications = cursor.fetchall()

    with conn.cursor() as cursor:
        cursor.execute(
            "select application_id, id, input_hash, evidence_level "
            "from candidate_assessment where is_current"
        )
        current = {
            application_id: (assessment_id, input_hash, level)
            for application_id, assessment_id, input_hash, level in cursor.fetchall()
        }

    superseded: list[int] = []
    inserts: list[tuple] = []
    by_level: collections.Counter[int] = collections.Counter()

    for application in applications:
        application_id = application[0]
        level, signals, reason, input_hash, source_refs = _assess_one(application, evidence)
        by_level[level] += 1
        existing = current.get(application_id)
        # A reviewed, documented proposal is never overwritten by the rules.
        if existing and existing[2] == 3:
            continue
        if existing and existing[1] == input_hash:
            continue
        if existing:
            superseded.append(existing[0])
        inserts.append(
            (
                application_id,
                level,
                {1: "application_detected", 2: "possible_rental_displacement", 3: "documented_demolition_proposal"}[level],
                reason,
                Jsonb(signals),
                Jsonb(source_refs),
                input_hash,
            )
        )

    if superseded:
        with conn.cursor() as cursor:
            cursor.execute(
                "update candidate_assessment set is_current = false "
                "where id = any(%s)",
                (superseded,),
            )
    if inserts:
        with conn.cursor() as cursor:
            cursor.executemany(
                "insert into candidate_assessment "
                "(application_id, evidence_level, classification, reason, signals, "
                " source_refs, input_hash) "
                "values (%s, %s, %s, %s, %s, %s, %s) "
                "on conflict (application_id, input_hash) do nothing",
                inserts,
            )
    if commit:
        conn.commit()

    return {
        "applications": len(applications),
        "written": len(inserts),
        "superseded": len(superseded),
        "by_level": dict(by_level),
    }


def candidate_queue(
    conn: psycopg.Connection,
    *,
    limit: int = 50,
    min_level: int = 2,
    since: str | None = None,
) -> list[dict]:
    """Current assessments, highest evidence first, for the review queue."""
    conditions = ["ca.is_current", "ca.evidence_level >= %(min_level)s"]
    params: dict = {"min_level": min_level, "limit": limit}
    if since:
        conditions.append("a.submitted_at >= %(since)s")
        params["since"] = since

    sql = f"""
        select ca.id, ca.evidence_level, ca.classification, ca.reason, ca.signals,
               a.id, a.application_number, a.application_type, a.status,
               a.submitted_at, a.ward_name, a.aic_url,
               p.id as property_id, p.display_address
        from candidate_assessment ca
        join application a on a.id = ca.application_id
        left join property_link pl
               on pl.entity_type = 'application' and pl.entity_id = a.id
              and pl.is_primary
        left join property p on p.id = pl.property_id
        where {' and '.join(conditions)}
        order by ca.evidence_level desc,
                 (ca.signals->>'rental_language')::boolean desc nulls last,
                 a.submitted_at desc nulls last
        limit %(limit)s
    """
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        rows = cursor.fetchall()

    results = []
    for row in rows:
        results.append(
            {
                "assessment_id": row[0],
                "evidence_level": row[1],
                "classification": row[2],
                "reason": row[3],
                "signals": row[4],
                "application_id": row[5],
                "application_number": row[6],
                "application_type": row[7],
                "status": row[8],
                "submitted_at": row[9],
                "ward_name": row[10],
                "aic_url": row[11],
                "property_id": row[12],
                "address": row[13],
            }
        )
    return results
