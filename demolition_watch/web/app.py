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

from demolition_watch import __version__, config
from demolition_watch.web import queries, session
from demolition_watch.web.admin import router as admin_router
from demolition_watch.web.subscribe import router as subscribe_router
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
    async def admin_guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/admin") and path != "/admin/login":
            if session.verify(request.cookies.get(session.COOKIE_NAME)) is None:
                return RedirectResponse("/admin/login", status_code=303)
        response = await call_next(request)
        if path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, conn: psycopg.Connection = Depends(get_conn)):
        return render(
            request,
            "index.html",
            stats=queries.overview(conn),
            candidates=queries.recent_candidates(conn, limit=8),
        )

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
