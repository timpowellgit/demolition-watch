"""Add published planning and rental-building context to the permit leads."""

from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from urllib.parse import urlsplit

import psycopg

from demolition_watch.salvage import HISTORY_DAYS, location_key

PLANNING_SOURCE = "https://open.toronto.ca/dataset/development-applications/"
PLANNING_LOOKUP = "https://www.toronto.ca/city-government/planning-development/application-information-centre/"
BUILDING_SOURCE = "https://open.toronto.ca/dataset/apartment-building-registration/"
PROPOSED_DEMOLITION = re.compile(
    r"\b(?:propos(?:e[sd]?|al)\s+to\s+demolish|"
    r"proposed\s+demolition\s+of|demolish(?:ing)?\s+(?:the\s+)?existing)\b",
    re.I,
)
DEMOLITION_EXCLUDED = re.compile(
    r"\b(?:no demolition|demolition (?:is )?not proposed|(?:no plans|does not propose) to demolish)\b",
    re.I,
)


def city_planning_url(value: str | None) -> str:
    if value:
        try:
            parsed = urlsplit(value)
            if (parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
                    and (parsed.hostname == "toronto.ca" or parsed.hostname.endswith(".toronto.ca"))):
                return value
        except ValueError:
            pass
    return PLANNING_LOOKUP


def add_public_context(conn: psycopg.Connection, snapshot: dict | None) -> dict | None:
    if not snapshot:
        return None

    records = snapshot["records"]
    addresses = {location_key(record["address"]) for record in records}
    buildings = defaultdict(set)
    today = dt.date.fromisoformat(snapshot["today"])
    try:
        for row in conn.execute("""
            select rb.site_address, rb.year_built, rb.storeys
            from rental_building rb
            where rb.source = 'rentsafe' and (rb.year_built is not null or rb.storeys is not null)
        """).fetchall():
            key = location_key(row["site_address"] or "")
            if key in addresses:
                buildings[key].add((row["year_built"], row["storeys"]))

        planning = []
        seen = set()
        for row in conn.execute("""
            select a.application_number, a.submitted_at, a.description, a.aic_url,
                   a.status, p.display_address
            from application a
            join property_link pl on pl.entity_type = 'application' and pl.entity_id = a.id
            join property p on p.id = pl.property_id
            where a.submitted_at between %s and %s and a.description ilike '%%demol%%'
            order by a.submitted_at desc, a.application_number, p.id
        """, (today - dt.timedelta(days=HISTORY_DAYS - 1), today)).fetchall():
            key = location_key(row["display_address"])
            identity = (row["application_number"], key)
            description = row["description"] or ""
            if (key in addresses or identity in seen
                    or DEMOLITION_EXCLUDED.search(description) or not PROPOSED_DEMOLITION.search(description)):
                continue
            seen.add(identity)
            planning.append({
                "address": row["display_address"],
                "number": row["application_number"],
                "filed": row["submitted_at"].isoformat(),
                "status": row["status"],
                "url": city_planning_url(row["aic_url"]),
            })
            if len(planning) >= 30:
                break
    finally:
        conn.rollback()

    for record in records:
        matches = buildings.get(location_key(record["address"]), set())
        if len(matches) == 1:
            year, storeys = next(iter(matches))
            record["rental_building"] = {
                "year": year if year and 1700 <= year <= today.year else None,
                "storeys": storeys if storeys and storeys > 0 else None,
            }
    snapshot.update(planning=planning, planning_source=PLANNING_SOURCE, building_source=BUILDING_SOURCE)
    return snapshot
