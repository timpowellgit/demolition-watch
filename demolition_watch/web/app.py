"""The public site: server-rendered pages plus a small read-only JSON API."""

from __future__ import annotations

from __future__ import annotations

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles

import datetime
import email.utils
import html

from demolition_watch import __version__, config, salvage
from demolition_watch.notify import service as notify_service
from demolition_watch.web import queries, session
from demolition_watch.web.admin import router as admin_router
from demolition_watch.web.subscribe import router as subscribe_router
from demolition_watch.web.salvage_context import add_public_context
from demolition_watch.web.templating import (
    BASE_DIR,
    LEVEL_NAMES,
    LEVEL_SHORT,
    slugify,
    templates,
)


def create_app() -> FastAPI:
    app = FastAPI(title="Demolition Watch", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    def get_conn():
        conn = queries.connect()
        try:
            yield conn
        finally:
            conn.close()

    def render(request: Request, name: str, **context) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request, name=name, context={"request": request, **context}
        )

    app.include_router(subscribe_router)
    app.include_router(admin_router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        path = request.url.path
        if path.startswith("/admin") and path != "/admin/login":
            if session.verify(request.cookies.get(session.COOKIE_NAME)) is None:
                return RedirectResponse("/admin/login", status_code=303)

        response = await call_next(request)
        headers = response.headers
        headers["X-Content-Type-Options"] = "nosniff"
        headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        headers["X-Frame-Options"] = "DENY"
        headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'; object-src 'none'; "
            "img-src 'self' data: blob: https://tiles.openfreemap.org; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self' https://tiles.openfreemap.org; "
            "worker-src 'self' blob:; font-src 'self'; "
            "frame-src https://www.google.com https://maps.google.com"
        )
        if config.SITE_URL.startswith("https://"):
            headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if path.startswith("/static/"):
            headers["Cache-Control"] = "public, max-age=3600"
        elif (
            path.startswith("/admin")
            or path.startswith("/subscribe")
            or path.startswith("/unsubscribe")
            or path == "/healthz"
        ):
            headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, conn: psycopg.Connection = Depends(get_conn)):
        return render(
            request,
            "index.html",
            stats=queries.overview(conn),
            candidates=queries.recent_candidates(conn, limit=8),
        )

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        return render(request, "about.html", contact=config.CONTACT or "the project address")

    @app.get("/search", response_class=HTMLResponse)
    def search(
        request: Request,
        q: str = "",
        conn: psycopg.Connection = Depends(get_conn),
    ):
        results = queries.search(conn, q) if q.strip() else []
        return render(request, "search.html", query=q, results=results)

    @app.get("/property/{property_id}")
    def property_without_slug(property_id: int):
        return RedirectResponse(url=f"/property/{property_id}/", status_code=307)

    @app.get("/property/{property_id}/{slug}", response_class=HTMLResponse)
    def property_page(
        request: Request,
        property_id: int,
        slug: str,
        conn: psycopg.Connection = Depends(get_conn),
    ):
        detail = queries.property_detail(conn, property_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Property not found")
        canonical = slugify(detail["property"]["display_address"])
        if slug != canonical:
            return RedirectResponse(
                url=f"/property/{property_id}/{canonical}", status_code=301
            )
        return render(
            request,
            "property.html",
            detail=detail,
            canonical_url=f"{config.SITE_URL}/property/{property_id}/{canonical}",
            subscribed=request.query_params.get("subscribed"),
        )

    @app.get("/map", response_class=HTMLResponse)
    def map_page(
        request: Request,
        conn: psycopg.Connection = Depends(get_conn),
    ):
        return render(request, "map.html", years=queries.years_with_data(conn))

    @app.get("/data", response_class=HTMLResponse)
    def data_page(
        request: Request,
        conn: psycopg.Connection = Depends(get_conn),
    ):
        return render(request, "data.html", dashboard=queries.dashboard(conn))

    @app.get("/salvage", response_class=HTMLResponse)
    def salvage_page(request: Request, conn: psycopg.Connection = Depends(get_conn)):
        return render(request, "salvage.html", snapshot=add_public_context(conn, salvage.snapshot()))

    @app.get("/salvage-feed.xml")
    def salvage_feed():
        return Response(salvage.issued_feed(salvage.snapshot(), config.SITE_URL), media_type="application/rss+xml")

    @app.get("/api/geojson")
    def geojson(
        level: int = 1,
        year: int | None = None,
        status: str | None = None,
        conn: psycopg.Connection = Depends(get_conn),
    ) -> JSONResponse:
        level = max(1, min(level, 3))
        features = []
        for row in queries.map_features(
            conn, min_level=level, year=year, status=status
        ):
            features.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [
                            float(row["longitude"]),
                            float(row["latitude"]),
                        ],
                    },
                    "properties": {
                        "id": row["id"],
                        "address": row["display_address"],
                        "level": row["level"],
                        "url": f"/property/{row['id']}/{slugify(row['display_address'])}",
                        "latest": row["latest"].isoformat() if row["latest"] else None,
                    },
                }
            )
        return JSONResponse(
            {"type": "FeatureCollection", "features": features},
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.get("/healthz")
    def healthz(conn: psycopg.Connection = Depends(get_conn)):
        try:
            with conn.cursor() as cursor:
                cursor.execute("select 1")
                cursor.fetchone()
        except Exception:  # noqa: BLE001 - health must not raise
            return JSONResponse({"ok": False, "database": "down"}, status_code=503)
        return JSONResponse({"ok": True, "database": "up", "version": __version__})

    @app.get("/feed.xml")
    def feed(conn: psycopg.Connection = Depends(get_conn)):
        items = []
        for row in notify_service.recent_feed(conn, limit=50):
            url = f"{config.SITE_URL}/property/{row['property_id']}/{slugify(row['display_address'] or '')}"
            published = email.utils.format_datetime(row["assessed_at"])
            title = f"{LEVEL_NAMES.get(row['evidence_level'], 'Update')}: {row['display_address'] or 'Toronto'}"
            items.append(
                "<item>"
                f"<title>{html.escape(title)}</title>"
                f"<link>{html.escape(url)}</link>"
                f"<guid isPermaLink=\"false\">assessment-{row['assessed_at'].timestamp():.0f}-{row['property_id']}</guid>"
                f"<pubDate>{published}</pubDate>"
                f"<description>{html.escape(row['reason'] or '')}</description>"
                "</item>"
            )
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0"><channel>'
            "<title>Demolition Watch</title>"
            f"<link>{config.SITE_URL}/</link>"
            "<description>Development applications at Toronto rental addresses, with evidence.</description>"
            + "".join(items)
            + "</channel></rss>"
        )
        return Response(content=body, media_type="application/rss+xml")

    @app.get("/readyz")
    def readyz(conn: psycopg.Connection = Depends(get_conn)):
        """Liveness plus data freshness, for an external uptime check."""
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "select max(finished_at) as last_ingest from ingestion_run "
                    "where status in ('succeeded', 'skipped')"
                )
                finished = cursor.fetchone()["last_ingest"]
        except Exception:  # noqa: BLE001
            return JSONResponse({"ok": False, "database": "down"}, status_code=503)
        if finished is None:
            return JSONResponse(
                {"ok": False, "database": "up", "last_ingest": None,
                 "reason": "no successful ingestion"},
                status_code=503,
            )
        age_hours = (datetime.datetime.now(datetime.UTC) - finished).total_seconds() / 3600
        fresh = age_hours <= 36
        return JSONResponse(
            {
                "ok": fresh,
                "database": "up",
                "last_ingest": finished.isoformat(),
                "age_hours": round(age_hours, 1),
            },
            status_code=200 if fresh else 503,
        )

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots():
        return (
            "User-agent: *\nAllow: /\n"
            f"Sitemap: {config.SITE_URL}/sitemap.xml\n"
        )

    @app.get("/sitemap.xml")
    def sitemap(conn: psycopg.Connection = Depends(get_conn)):
        with conn.cursor() as cursor:
            cursor.execute(
                """
                select p.id, p.display_address, max(a.updated_at) as updated
                from property p
                join property_link pl
                       on pl.property_id = p.id and pl.entity_type = 'application'
                join application a on a.id = pl.entity_id
                group by p.id
                order by updated desc nulls last
                limit 20000
                """
            )
            rows = cursor.fetchall()
        conn.rollback()
        urls = []
        for row in rows:
            loc = f"{config.SITE_URL}/property/{row['id']}/{slugify(row['display_address'])}"
            lastmod = row["updated"].date().isoformat() if row["updated"] else ""
            urls.append(
                f"<url><loc>{loc}</loc>"
                + (f"<lastmod>{lastmod}</lastmod>" if lastmod else "")
                + "</url>"
            )
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(urls)
            + "</urlset>"
        )
        return Response(content=body, media_type="application/xml")

    @app.exception_handler(404)
    def not_found(request: Request, exc: HTTPException):
        return templates.TemplateResponse(
            request=request,
            name="404.html",
            context={"request": request},
            status_code=404,
        )

    return app


app = create_app()
