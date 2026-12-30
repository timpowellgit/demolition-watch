"""Build the public, read-only release. No server or private files are deployed."""

from __future__ import annotations

import datetime
import email.utils
import html
import json
import os
import pathlib
import shutil
from types import SimpleNamespace
from urllib.parse import urlsplit

import psycopg

from demolition_watch import config, register, salvage, tracking
from demolition_watch.notify import service as notify_service
from demolition_watch.sources import catalog
from demolition_watch.web import briefs, queries
from demolition_watch.web.salvage_context import add_public_context
from demolition_watch.web.templating import BASE_DIR, LEVEL_NAMES, slugify, templates

MAX_FILES = 20_000
MAX_FILE_BYTES = 25 * 1024 * 1024


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def source_status(
    conn: psycopg.Connection, max_age_hours: float, allow_stale: bool = False
) -> dict:
    """Require every configured source, not just one recent successful source.

    A code-only publish reuses the database as it stands; a later failed run
    does not invalidate the last good import, so callers may ask for the latest
    successful run instead of refusing.
    """
    statuses = ("succeeded", "skipped")
    sql = (
        "select distinct on (source) source, status, finished_at "
        ", (select latest.status from ingestion_run latest where latest.source = r.source "
        "order by latest.id desc limit 1) as latest_status "
        "from ingestion_run r where source = any(%s)"
        + (" and status = any(%s)" if allow_stale else "")
        + " order by source, id desc"
    )
    params = (list(catalog.DATASET_ORDER),) if not allow_stale else (
        list(catalog.DATASET_ORDER), list(statuses)
    )
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        rows = {row["source"]: row for row in cursor.fetchall()}
    conn.rollback()
    now = datetime.datetime.now(datetime.UTC)
    for source in catalog.DATASET_ORDER:
        row = rows.get(source)
        if not row or row["status"] not in statuses or not row["finished_at"]:
            raise ValueError(f"Cannot publish: {source} has no successful run")
        if not allow_stale and (now - row["finished_at"]).total_seconds() > max_age_hours * 3600:
            raise ValueError(f"Cannot publish: {source} is older than {max_age_hours:g} hours")
    return {
        "stale_sources": [key for key, row in rows.items()
                          if row.get("latest_status", row["status"]) not in statuses
                          or (now - row["finished_at"]).total_seconds() > max_age_hours * 3600],
        "generated_at": now.isoformat(),
        "data_as_of": min(row["finished_at"] for row in rows.values()).isoformat(),
        "sources": {key: row["finished_at"].isoformat() for key, row in rows.items()},
    }


def public_index(conn: psycopg.Connection, since: str | None = None) -> list[dict]:
    """Explicit public fields only; never export whole tables or SELECT * to JSON."""
    with conn.cursor() as cursor:
        cursor.execute(
            """
            select p.id, p.display_address, p.ward_name, p.latitude, p.longitude, p.municipality,
                   array_agg(distinct da.rental_address) filter
                       (where trim(da.approval_type) ilike 'Demolition%%'
                   ) as approval_addresses,
                   coalesce(jsonb_agg(distinct jsonb_build_object(
                       'number', a.application_number, 'level', coalesce(ca.evidence_level, 1),
                       'year', extract(year from a.submitted_at)::int,
                       'status', a.status, 'submitted', a.submitted_at
                   )) filter (where a.id is not null), '[]'::jsonb) as applications
            from property p
            join property_link pl on pl.property_id = p.id
                and pl.entity_type in ('application', 'demolition_approval', 'rental_building')
            left join demolition_approval da on pl.entity_type = 'demolition_approval' and da.id = pl.entity_id
            left join application a on pl.entity_type = 'application' and a.id = pl.entity_id
            left join candidate_assessment ca on ca.application_id = a.id and ca.is_current
            group by p.id
            -- The cutoff trims Toronto's long history. Other municipalities
            -- publish smaller feeds and sometimes no dates at all, so they are
            -- kept in full rather than silently dropped.
            having (%(since)s::date is null
                    or p.municipality <> 'toronto'
                    or max(a.submitted_at) is null
                    or max(a.submitted_at) >= %(since)s::date
                    or bool_or(ca.evidence_level = 3)
                    or bool_or(a.application_code in ('OZ','SA') and
                               (ca.evidence_level = 2 or a.status in
                               ('Under Review','Application Received','Appeal Received','OMB Appeal','Circulated',
                                'OMB Approved','Council Approved','NOAC Issued','OMB Partially Approved')))
                    or bool_or(pl.entity_type = 'demolition_approval'))
            order by p.id
            """,
            {"since": since},
        )
        rows = cursor.fetchall()
    conn.rollback()
    for row in rows:
        row["approved"] = any(register.matches(row["display_address"], {"rental_address": address})
                              for address in row.pop("approval_addresses") or ())
        row["url"] = f"/property/{row['id']}/{slugify(row['display_address'])}"
        row["level"] = 3 if row["approved"] else max(
            (app["level"] for app in row["applications"]), default=0
        )
    return rows


def validate_assets(output: pathlib.Path) -> dict:
    files = [path for path in output.rglob("*") if path.is_file()]
    if len(files) > MAX_FILES:
        raise ValueError(f"Export has {len(files)} files; free hosting limit is {MAX_FILES}")
    for path in files:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"Asset exceeds the free hosting size limit: {path.relative_to(output)}")
    return {"files": len(files), "bytes": sum(path.stat().st_size for path in files)}


def export_site(
    output: pathlib.Path,
    *,
    max_age_hours: float = 36,
    limit: int | None = None,
    since: str | None = None,
    allow_stale: bool = False,
) -> dict:
    """Render a fresh directory. A limited export is a local preview, never deploy it."""
    origin = urlsplit(config.SITE_URL)
    if origin.scheme not in ("http", "https") or not origin.netloc or origin.path not in ("", "/"):
        raise ValueError("SITE_URL must be an absolute HTTP(S) origin without a path")
    if origin.username or origin.password or origin.query or origin.fragment:
        raise ValueError("SITE_URL cannot contain credentials, a query, or a fragment")
    output = output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Export directory must be empty; choose a new directory")

    conn = queries.connect()
    try:
        # Queries may roll back between reads. Make every transaction read-only.
        conn.execute("set default_transaction_read_only = on")
        conn.commit()
        status = source_status(conn, max_age_hours, allow_stale)
        context = tracking.context()
        status["context_sources"] = context["sources"]
        rows = public_index(conn, since)
        if limit is not None:
            rows = rows[:limit]
        if not rows:
            raise ValueError("Cannot publish an empty property dataset")
        if len(rows) + 30 > MAX_FILES:
            raise ValueError("Property pages exceed the free asset allowance; do not upgrade automatically")
        output.mkdir(parents=True, exist_ok=True)
        env = templates.env.overlay()
        env.globals = dict(templates.env.globals)
        env.globals.update(
            pipeline=context["pipeline"], pipeline_source=context["sources"].get("pipeline"),
            static_release=True, email_enabled=False, site_url=config.SITE_URL,
            data_as_of=status["data_as_of"],
            delayed_sources={catalog.DATASETS[key].title: status["sources"][key]
                             for key in status.get("stale_sources", [])},
            url_for=lambda name, path: f"/static/{path.lstrip('/')}",
        )

        def write(path: str, content: str):
            destination = output / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")

        def render(path: str, template: str, **context):
            request = SimpleNamespace(url=SimpleNamespace(path="/" if path == "index.html" else "/" + path.removesuffix(".html")))
            write(path, env.get_template(template).render(request=request, **context))

        today = datetime.datetime.now(tracking.TORONTO).date()
        upcoming = tracking.calendar(context, today)
        dashboard = queries.dashboard(conn)
        fields = ("external_id", "ibms_address", "rental_address", "rh_file_number", "ward",
                  "check", "approval_type", "approval_date", "units_demolished", "units_replaced",
                  "units_demolished_affordable", "units_replaced_affordable", "demolition_permit_issued",
                  "second_demolition_permit_issued", "units_subject_to_permit", "staff_report_url",
                  "amending_staff_report_url", "counted", "anchor", "check_bands",
                  "units_demolished_mid_range", "units_demolished_high_end",
                  "units_replaced_mid_range", "units_replaced_high_end")
        records = [{field: row.get(field) for field in fields} for row in dashboard.get("records", [])]
        for record in records:
            record["project_addresses"] = sorted(register.explicit_addresses(record["ibms_address"]))
            record["addresses"] = sorted(register.explicit_addresses(record["rental_address"]))
        profiles, pages = {}, []
        if os.getenv("DW_BRIEFS") == "1":
            edition = briefs.load(required=True)
            briefs.scope_decisions(edition, records)
            briefs.hearing_aliases(edition, upcoming)
            profiles, pages = briefs.publish(conn, edition, records, rows, context, upcoming, today,
                                              env, render, write, status)
        write("public/decisions.json", _json(records))
        render("data.html", "data.html", dashboard=dashboard)
        render("index.html", "index.html", stats=queries.overview(conn),
               candidates=queries.recent_candidates(conn), meetings=upcoming)
        render("search.html", "search.html", query="", results=[], meetings=upcoming)
        render("map.html", "map.html", years=queries.years_with_data(conn), meetings=upcoming)
        hearing_by_address = {}
        for item in upcoming:
            addresses = {key for label in item.get("addresses", []) for key in register.explicit_addresses(label)}
            addresses.update(item.get("reviewed_addresses", []))
            for key in addresses:
                hearing_by_address.setdefault(key, []).append(item)
        render("meetings.html", "meetings.html", meetings=upcoming, today=today,
               sources=context["sources"])
        write("public/meetings.json", _json(upcoming))
        salvage_snapshot = add_public_context(conn, salvage.snapshot())
        render("salvage.html", "salvage.html", snapshot=salvage_snapshot)
        if salvage_snapshot:
            # Published so a code-only rebuild can reuse it without touching
            # the City's feeds.
            write("public/salvage.json", _json(salvage_snapshot))
        write("salvage-feed.xml", salvage.issued_feed(salvage_snapshot, config.SITE_URL))
        if salvage_snapshot:
            status["permit_sources"] = salvage_snapshot.get("city_as_of", {})
            status["failed_permit_cities"] = salvage_snapshot.get("failed_cities", [])
            status["unavailable_details"] = salvage_snapshot.get("unavailable_details", [])
            status["salvage_as_of"] = salvage_snapshot["as_of"]
            status["salvage_source_version"] = salvage_snapshot["source_version"]
        render("about.html", "about.html", contact=config.CONTACT or "the repository issue tracker")
        render("404.html", "404.html")
        sitemap = [f"<url><loc>{html.escape(config.SITE_URL)}/salvage</loc></url>"]
        sitemap.extend(f"<url><loc>{html.escape(config.SITE_URL + path)}</loc></url>" for path in pages)
        for start in range(0, len(rows), 500):
            batch = rows[start:start + 500]
            details = queries.property_details(conn, [row['id'] for row in batch])
            for row in batch:
                addresses = register.explicit_addresses(row["display_address"])
                hearings = (hearing_by_address.get(next(iter(addresses)), [])
                            if len(addresses) == 1 and row.get("municipality") == "toronto" else [])
                related = (profiles.get(next(iter(addresses)), [])
                           if len(addresses) == 1 and row.get("municipality") == "toronto" else [])
                if profiles:
                    briefs.scope_property(row, details[row["id"]], related)
                render(row["url"].lstrip("/") + ".html", "property.html", detail=details[row['id']], hearings=hearings, related=related,
                       canonical_url=config.SITE_URL + row["url"], subscribed=None)
                sitemap.append(f"<url><loc>{html.escape(config.SITE_URL + row['url'])}</loc></url>")
            print(f"exported {start + len(batch)} property pages", flush=True)

        search = [{key: row[key] for key in ("display_address", "ward_name", "url", "level", "applications")} for row in rows]
        for item in search:
            addresses = register.explicit_addresses(item["display_address"])
            if len(addresses) > 1:
                item["aliases"] = sorted(addresses)
        write("public/search.json", _json(search))
        features = []
        for row in rows:
            if row["latitude"] is not None and row["longitude"] is not None:
                features.append({
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [float(row["longitude"]), float(row["latitude"])]},
                    "properties": {"address": row["display_address"], "url": row["url"],
                                   "level": row["level"], "approved": row["approved"],
                                   "applications": row["applications"]},
                })
        write("public/map.json", _json({"type": "FeatureCollection", "features": features}))
        write("public/status.json", _json({**status, "mode": "static", "properties": len(rows), "preview": limit is not None}))
        write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {config.SITE_URL}/sitemap.xml\n")
        write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>'
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(sitemap) + "</urlset>")
        # RSS uses only public application/assessment fields, never delivery records.
        items = []
        published_ids = {row["id"] for row in rows}
        for row in notify_service.recent_feed(conn, limit=50):
            if row["property_id"] not in published_ids:
                continue
            url = f"{config.SITE_URL}/property/{row['property_id']}/{slugify(row['display_address'])}"
            title = f"{row['display_address']} — {LEVEL_NAMES[row['evidence_level']]}"
            if row["evidence_level"] == 2:
                title += " (unverified)"
            guid = f"{row['application_number']}-{row['assessed_at'].isoformat()}"
            items.append(f"<item><title>{html.escape(title)}</title><link>{html.escape(url)}</link>"
                         f'<guid isPermaLink="false">{html.escape(guid)}</guid>'
                         f"<pubDate>{email.utils.format_datetime(row['assessed_at'])}</pubDate>"
                         f"<description>{html.escape(row['reason'] or '')} "
                         "An application is not an eviction notice.</description></item>")
        write("feed.xml", '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
              '<title>Demolition Watch</title><description>Toronto application flags, unverified unless stated.</description>'
              f'<link>{html.escape(config.SITE_URL)}/</link>' + "".join(items) + "</channel></rss>")
        shutil.copytree(BASE_DIR / "static", output / "static")
        write("_headers", """/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: geolocation=(), microphone=(), camera=()
  Content-Security-Policy: default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'; img-src 'self' data: blob: https://tiles.openfreemap.org; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self' https://tiles.openfreemap.org; worker-src 'self' blob:; font-src 'self'; frame-src https://www.google.com https://maps.google.com
  Cache-Control: public, max-age=60
/static/*
  Cache-Control: public, max-age=3600
/public/status.json
  Cache-Control: no-store
""")
        return {**status, "properties": len(rows), **validate_assets(output)}
    finally:
        conn.close()
