"""Read queries for the public site. Every value comes from the database."""

from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from demolition_watch import config


def connect() -> psycopg.Connection:
    return psycopg.connect(
        config.APP_DATABASE_URL, row_factory=dict_row
    )


def overview(conn: psycopg.Connection) -> dict:
    with conn.cursor() as cursor:
        cursor.execute(
            "select count(*) as applications, "
            "(select count(*) from property) as properties "
            "from application"
        )
        counts = cursor.fetchone()
        cursor.execute(
            "select count(*) as candidates from candidate_assessment "
            "where is_current and evidence_level = 2"
        )
        candidates = cursor.fetchone()["candidates"]
        cursor.execute(
            "select count(*) as approvals, "
            "coalesce(sum(units_demolished), 0) as demolished, "
            "coalesce(sum(units_replaced), 0) as replaced "
            "from demolition_approval"
        )
        register = cursor.fetchone()
        cursor.execute(
            "select count(*) as recent from application "
            "where submitted_at >= current_date - interval '30 days'"
        )
        recent = cursor.fetchone()["recent"]
    conn.rollback()
    return {**counts, "candidates": candidates, "recent": recent, **register}


def recent_candidates(conn: psycopg.Connection, limit: int = 8) -> list[dict]:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            select ca.evidence_level, ca.reason, ca.signals,
                   a.id as application_id, a.application_number, a.application_code,
                   a.submitted_at, a.status,
                   p.id as property_id, p.display_address, p.ward_name
            from candidate_assessment ca
            join application a on a.id = ca.application_id
            left join property_link pl
                   on pl.entity_type = 'application' and pl.entity_id = a.id
                  and pl.is_primary
            left join property p on p.id = pl.property_id
            where ca.is_current and ca.evidence_level = 2
            order by a.submitted_at desc nulls last
            limit %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    conn.rollback()
    return rows


def search(conn: psycopg.Connection, query: str, limit: int = 40) -> list[dict]:
    term = f"%{query.strip()}%"
    with conn.cursor() as cursor:
        cursor.execute(
            """
            select p.id, p.display_address, p.ward_name,
                   max(ca.evidence_level) as level,
                   count(distinct a.id) as applications,
                   max(a.submitted_at) as latest
            from property p
            left join property_link pl
                   on pl.property_id = p.id and pl.entity_type = 'application'
            left join application a on a.id = pl.entity_id
            left join candidate_assessment ca
                   on ca.application_id = a.id and ca.is_current
            where p.display_address ilike %s
               or exists (
                    select 1 from property_link pl2
                    join application a2 on a2.id = pl2.entity_id
                    where pl2.property_id = p.id
                      and pl2.entity_type = 'application'
                      and a2.application_number ilike %s
               )
            group by p.id
            order by level desc nulls last, p.display_address
            limit %s
            """,
            (term, term, limit),
        )
        rows = cursor.fetchall()
    conn.rollback()
    return rows


def property_detail(conn: psycopg.Connection, property_id: int) -> dict | None:
    return property_details(conn, [property_id]).get(property_id)


def property_details(conn: psycopg.Connection, property_ids: list[int]) -> dict[int, dict]:
    """Fetch a batch with the same content and per-property event limit as a page."""
    if not property_ids:
        return {}
    with conn.cursor() as cursor:
        cursor.execute("select * from property where id = any(%s)", (property_ids,))
        details = {row['id']: {'property': row, 'applications': [], 'approvals': [],
                              'buildings': [], 'events': [], 'level': 1}
                   for row in cursor.fetchall()}
    if not details:
        conn.rollback()
        return {}

    def attach(rows: list[dict], key: str) -> None:
        for row in rows:
            property_id = row.pop('_property_id')
            details[property_id][key].append(row)

    with conn.cursor() as cursor:
        cursor.execute(
            """
            select pl.property_id as _property_id, a.*, ca.evidence_level,
                   ca.classification, ca.reason, ca.signals
            from application a
            join property_link pl
                   on pl.entity_type = 'application' and pl.entity_id = a.id
            left join candidate_assessment ca
                   on ca.application_id = a.id and ca.is_current
            where pl.property_id = any(%s)
            order by a.submitted_at desc nulls last, a.application_number
            """,
            (property_ids,),
        )
        attach(cursor.fetchall(), 'applications')

        cursor.execute(
            """
            select pl.property_id as _property_id, da.*
            from demolition_approval da
            join property_link pl
                   on pl.entity_type = 'demolition_approval' and pl.entity_id = da.id
            where pl.property_id = any(%s)
            order by da.approval_date desc nulls last
            """,
            (property_ids,),
        )
        attach(cursor.fetchall(), 'approvals')

        cursor.execute(
            """
            select pl.property_id as _property_id, rb.*
            from rental_building rb
            join property_link pl
                   on pl.entity_type = 'rental_building' and pl.entity_id = rb.id
            where pl.property_id = any(%s)
            order by rb.source, rb.units desc nulls last
            """,
            (property_ids,),
        )
        attach(cursor.fetchall(), 'buildings')

        cursor.execute(
            """
            select _property_id, id, event_type, field, old_value, new_value,
                   detected_at, application_number
            from (
                select pl.property_id as _property_id, e.id, e.event_type, e.field,
                       e.old_value, e.new_value, e.detected_at, a.application_number,
                       row_number() over (partition by pl.property_id
                                          order by e.detected_at desc, e.id desc) as position
                from application_event e
                join application a on a.id = e.application_id
                join property_link pl on pl.entity_type = 'application' and pl.entity_id = a.id
                where pl.property_id = any(%s) and e.event_type <> 'application_first_seen'
            ) ranked where position <= 25 order by detected_at desc, id desc
            """,
            (property_ids,),
        )
        attach(cursor.fetchall(), 'events')
    conn.rollback()

    for detail in details.values():
        levels = [row['evidence_level'] for row in detail['applications'] if row['evidence_level']]
        detail['level'] = 3 if detail['approvals'] else (max(levels) if levels else 0)
    return details


def map_features(
    conn: psycopg.Connection,
    *,
    min_level: int = 1,
    year: int | None = None,
    status: str | None = None,
) -> list[dict]:
    conditions = ["p.latitude is not null", "ca.evidence_level >= %(min_level)s"]
    params: dict = {"min_level": min_level}
    if year:
        conditions.append("extract(year from a.submitted_at) = %(year)s")
        params["year"] = year
    if status:
        conditions.append("a.status = %(status)s")
        params["status"] = status

    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            select p.id, p.display_address, p.latitude, p.longitude,
                   max(ca.evidence_level) as level,
                   max(a.submitted_at) as latest
            from property p
            join property_link pl
                   on pl.property_id = p.id and pl.entity_type = 'application'
            join application a on a.id = pl.entity_id
            join candidate_assessment ca
                   on ca.application_id = a.id and ca.is_current
            where {' and '.join(conditions)}
            group by p.id
            order by level desc, latest desc
            """,
            params,
        )
        rows = cursor.fetchall()
    conn.rollback()
    return rows


def dashboard(conn: psycopg.Connection) -> dict:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            select extract(year from approval_date)::int as year,
                   count(*) as projects,
                   coalesce(sum(units_demolished), 0) as demolished,
                   coalesce(sum(units_demolished_affordable), 0) as demolished_affordable,
                   coalesce(sum(units_demolished_mid_range), 0) as demolished_mid,
                   coalesce(sum(units_demolished_high_end), 0) as demolished_high,
                   coalesce(sum(units_replaced), 0) as replaced,
                   coalesce(sum(units_replaced_affordable), 0) as replaced_affordable,
                   coalesce(sum(units_replaced_mid_range), 0) as replaced_mid,
                   coalesce(sum(units_replaced_high_end), 0) as replaced_high
            from demolition_approval
            where approval_date is not null
            group by 1 order by 1
            """
        )
        years = cursor.fetchall()

        cursor.execute(
            """
            select ward, count(*) as projects,
                   coalesce(sum(units_demolished), 0) as demolished,
                   coalesce(sum(units_replaced), 0) as replaced
            from demolition_approval
            where ward is not null
            group by ward order by demolished desc limit 12
            """
        )
        wards = cursor.fetchall()

        cursor.execute(
            """
            select count(*) as projects,
                   coalesce(sum(units_demolished), 0) as demolished,
                   coalesce(sum(units_demolished_affordable), 0) as demolished_affordable,
                   coalesce(sum(units_demolished_mid_range), 0) as demolished_mid,
                   coalesce(sum(units_demolished_high_end), 0) as demolished_high,
                   coalesce(sum(units_replaced), 0) as replaced,
                   coalesce(sum(units_replaced_affordable), 0) as replaced_affordable,
                   coalesce(sum(units_replaced_mid_range), 0) as replaced_mid,
                   coalesce(sum(units_replaced_high_end), 0) as replaced_high
            from demolition_approval
            """
        )
        totals = cursor.fetchone()
    conn.rollback()
    return {"years": years, "wards": wards, "totals": totals}


def years_with_data(conn: psycopg.Connection) -> list[int]:
    with conn.cursor() as cursor:
        cursor.execute(
            "select distinct extract(year from submitted_at)::int as year "
            "from application where submitted_at is not null "
            "order by 1 desc"
        )
        rows = cursor.fetchall()
    conn.rollback()
    return [row["year"] for row in rows]
