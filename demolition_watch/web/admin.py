"""Authenticated review interface.

Small on purpose: one operator, one queue, one document at a time. Every write
requires a same-origin request, a CSRF token and a valid session; every
decision is recorded and cannot be edited afterwards.
"""

from __future__ import annotations

import collections
import datetime
import hashlib
import time

import psycopg
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from demolition_watch import config
from demolition_watch.review import extract
from demolition_watch.web import session
from demolition_watch.web.templating import templates

router = APIRouter(prefix="/admin")

FAILED_LOGINS: dict[str, list[float]] = collections.defaultdict(list)
LOGIN_WINDOW = 15 * 60
LOGIN_LIMIT = 5


def _connect() -> psycopg.Connection:
    return psycopg.connect(
        config.APP_DATABASE_URL or config.DATABASE_URL, row_factory=dict_row
    )


def _render(request: Request, name: str, **context) -> HTMLResponse:
    subject = session.verify(request.cookies.get(session.COOKIE_NAME))
    token = request.cookies.get(session.COOKIE_NAME) or ""
    return templates.TemplateResponse(
        request=request,
        name=name,
        context={
            "request": request,
            "operator": subject,
            "csrf": session.csrf_token(token) if subject else "",
            **context,
        },
    )


def _same_origin(request: Request) -> bool:
    expected = str(request.base_url).rstrip("/")
    origin = request.headers.get("origin")
    if origin is not None:
        return origin.rstrip("/") == expected
    referer = request.headers.get("referer")
    if not referer:
        return False
    return referer.startswith(expected + "/")


def _guard_write(request: Request) -> str:
    subject = session.verify(request.cookies.get(session.COOKIE_NAME))
    if subject is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="Same-origin request required")
    return subject


def _check_csrf(request: Request, form_token: str | None) -> None:
    cookie = request.cookies.get(session.COOKIE_NAME) or ""
    if not session.csrf_valid(cookie, form_token):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token")


def _login_blocked(ip: str) -> bool:
    now = time.time()
    attempts = [t for t in FAILED_LOGINS[ip] if now - t < LOGIN_WINDOW]
    FAILED_LOGINS[ip] = attempts
    return len(attempts) >= LOGIN_LIMIT


# ------------------------------------------------------------------- sessions


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, error: str | None = None):
    if not session.admin_configured():
        return _render(request, "admin_login.html", error="unconfigured")
    return _render(request, "admin_login.html", error=error)


@router.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    csrf: str = Form(""),
):
    if not session.admin_configured():
        return RedirectResponse("/admin/login?error=unconfigured", status_code=303)
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="Same-origin request required")
    ip = request.client.host if request.client else "unknown"
    if _login_blocked(ip):
        return RedirectResponse("/admin/login?error=rate", status_code=303)

    if email.strip().lower() != config.ADMIN_EMAIL.lower() or not session.check_password(
        password
    ):
        FAILED_LOGINS[ip].append(time.time())
        return RedirectResponse("/admin/login?error=invalid", status_code=303)

    FAILED_LOGINS.pop(ip, None)
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(
        session.COOKIE_NAME,
        session.issue(config.ADMIN_EMAIL),
        httponly=True,
        samesite="lax",
        secure=config.SITE_URL.startswith("https://"),
        max_age=session.SESSION_TTL_SECONDS,
        path="/admin",
    )
    return response


@router.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="Same-origin request required")
    _check_csrf(request, csrf)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(session.COOKIE_NAME, path="/admin")
    return response


# ---------------------------------------------------------------------- queue


@router.get("", response_class=HTMLResponse)
def queue(request: Request):
    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                select ca.id, ca.evidence_level, ca.reason, ca.signals,
                       ca.assessed_at,
                       a.id as application_id, a.application_number, a.application_code,
                       a.status, a.submitted_at,
                       p.id as property_id, p.display_address
                from candidate_assessment ca
                join application a on a.id = ca.application_id
                left join property_link pl
                       on pl.entity_type = 'application' and pl.entity_id = a.id
                      and pl.is_primary
                left join property p on p.id = pl.property_id
                where ca.is_current and ca.evidence_level = 2
                  and not exists (
                    select 1 from review_record rr
                    where rr.application_id = a.id
                      and rr.created_at >= ca.assessed_at
                  )
                order by a.submitted_at desc nulls last
                limit 100
                """
            )
            candidates = cursor.fetchall()
            cursor.execute(
                "select count(*) as unreviewed from candidate_assessment "
                "where is_current and evidence_level = 2"
            )
            total = cursor.fetchone()["unreviewed"]
    finally:
        conn.close()
    return _render(request, "admin_queue.html", candidates=candidates, total=total)


# ------------------------------------------------------------------ candidate


def _load_candidate(conn: psycopg.Connection, assessment_id: int) -> dict | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            select ca.*, a.application_number, a.application_code, a.application_type,
                   a.status, a.submitted_at, a.description, a.aic_url,
                   p.id as property_id, p.display_address, p.ward_name
            from candidate_assessment ca
            join application a on a.id = ca.application_id
            left join property_link pl
                   on pl.entity_type = 'application' and pl.entity_id = a.id
                  and pl.is_primary
            left join property p on p.id = pl.property_id
            where ca.id = %s
            """,
            (assessment_id,),
        )
        candidate = cursor.fetchone()
        if candidate is None:
            return None

        cursor.execute(
            "select * from document_evidence where application_id = %s "
            "order by created_at desc",
            (candidate["application_id"],),
        )
        candidate["documents"] = cursor.fetchall()

        cursor.execute(
            "select * from review_record where application_id = %s "
            "order by created_at desc",
            (candidate["application_id"],),
        )
        candidate["reviews"] = cursor.fetchall()

        cursor.execute(
            "select rb.* from rental_building rb "
            "join property_link pl on pl.entity_type = 'rental_building' "
            "     and pl.entity_id = rb.id "
            "where pl.property_id = %s",
            (candidate["property_id"],),
        )
        candidate["buildings"] = cursor.fetchall()
    conn.rollback()
    return candidate


@router.get("/property/{property_id}/notice", response_class=HTMLResponse)
def printable_notice(request: Request, property_id: int):
    import io

    import segno

    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                select ca.reason, ca.source_refs, ca.assessed_at,
                       a.application_number, a.status, a.aic_url, a.submitted_at,
                       p.display_address, p.ward_name,
                       (ca.source_refs->'document'->>'id')::bigint as document_id,
                       rr.values, rr.reviewer, rr.created_at as reviewed_at
                from candidate_assessment ca
                join application a on a.id = ca.application_id
                join property_link pl
                       on pl.entity_type = 'application' and pl.entity_id = a.id
                join property p on p.id = pl.property_id
                left join lateral (
                    select values, reviewer, created_at from review_record
                    where application_id = a.id and decision = 'confirmed'
                    order by created_at desc limit 1
                ) rr on true
                where pl.property_id = %s and ca.is_current and ca.evidence_level = 3
                order by ca.assessed_at desc limit 1
                """,
                (property_id,),
            )
            notice = cursor.fetchone()
            if notice is None:
                raise HTTPException(
                    status_code=404,
                    detail="No verified demolition proposal at this address",
                )
            cursor.execute(
                "select * from document_evidence where id = %s", (notice["document_id"],)
            )
            document = cursor.fetchone()
    finally:
        conn.close()

    from demolition_watch.web.templating import slugify

    page_url = f"{config.SITE_URL}/property/{property_id}/{slugify(notice['display_address'])}"
    qr = segno.make(page_url, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=4, border=2, xmldecl=False, svgns=True)
    qr_svg = buffer.getvalue().decode("utf-8")

    return _render(
        request,
        "notice.html",
        notice=notice,
        document=document,
        page_url=page_url,
        qr_svg=qr_svg,
    )


@router.get("/candidate/{assessment_id}", response_class=HTMLResponse)
def candidate_page(request: Request, assessment_id: int, uploaded: str | None = None):
    conn = _connect()
    try:
        candidate = _load_candidate(conn, assessment_id)
    finally:
        conn.close()
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found")

    latest = candidate["documents"][0] if candidate["documents"] else None
    return _render(
        request,
        "admin_candidate.html",
        candidate=candidate,
        latest=latest,
        uploaded=uploaded,
    )


@router.post("/candidate/{assessment_id}/document")
async def upload_document(
    request: Request,
    assessment_id: int,
    file: UploadFile = File(...),
    document_url: str = Form(...),
    title: str = Form(...),
    retrieved_at: str = Form(""),
    csrf: str = Form(""),
):
    subject = _guard_write(request)
    _check_csrf(request, csrf)

    body = await file.read()
    if len(body) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Document is too large (25 MB limit)")
    if not body.startswith(b"%PDF"):
        raise HTTPException(status_code=415, detail="Only PDF documents are accepted")

    digest = hashlib.sha256(body).hexdigest()
    config.DOCUMENT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = config.DOCUMENT_DIR / f"{digest}.pdf"
    if not pdf_path.exists():
        pdf_path.write_bytes(body)

    try:
        analysis = extract.analyse(str(pdf_path))
    except Exception as error:  # noqa: BLE001 - report, do not store a broken doc
        raise HTTPException(
            status_code=422, detail=f"Could not read that PDF: {error}"
        ) from error

    text_path = config.DOCUMENT_DIR / f"{digest}.txt"
    if not text_path.exists():
        text_path.write_text(extract.extract_text(str(pdf_path)), encoding="utf-8")

    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "select application_id from candidate_assessment where id = %s",
                (assessment_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Candidate not found")
            cursor.execute(
                "insert into document_evidence "
                "(application_id, document_url, retrieved_at, title, sha256, "
                " stored_path, text_path, reviewer, units_existing, units_demolished, "
                " units_replaced, affordability, extraction) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "on conflict (sha256) do nothing returning id",
                (
                    row["application_id"],
                    document_url.strip(),
                    retrieved_at or datetime.date.today().isoformat(),
                    title.strip(),
                    digest,
                    str(pdf_path),
                    str(text_path),
                    subject,
                    analysis["units_existing"],
                    analysis["units_demolished"],
                    analysis["units_replaced"],
                    analysis["affordability"],
                    Jsonb(analysis),
                ),
            )
        conn.commit()
    finally:
        conn.close()

    return RedirectResponse(
        f"/admin/candidate/{assessment_id}?uploaded={digest[:8]}", status_code=303
    )


@router.post("/candidate/{assessment_id}/publish")
def publish(
    request: Request,
    assessment_id: int,
    document_id: int = Form(...),
    units_existing: str = Form(""),
    units_demolished: str = Form(""),
    units_replaced: str = Form(""),
    affordability: str = Form(""),
    note: str = Form(""),
    csrf: str = Form(""),
):
    subject = _guard_write(request)
    _check_csrf(request, csrf)

    def as_int(value: str) -> int | None:
        value = (value or "").strip()
        return int(value) if value.isdigit() else None

    values = {
        "units_existing": as_int(units_existing),
        "units_demolished": as_int(units_demolished),
        "units_replaced": as_int(units_replaced),
        "affordability": (affordability or "").strip() or None,
    }
    if values["units_demolished"] is None:
        raise HTTPException(
            status_code=422,
            detail="A documented demolition needs a unit count. Leave it blank and reject instead.",
        )

    conn = _connect()
    try:
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute(
                    "select ca.*, a.application_number from candidate_assessment ca "
                    "join application a on a.id = ca.application_id "
                    "where ca.id = %s and ca.is_current",
                    (assessment_id,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise HTTPException(status_code=409, detail="Assessment is not current")

                cursor.execute(
                    "select * from document_evidence where id = %s and application_id = %s",
                    (document_id, current["application_id"]),
                )
                document = cursor.fetchone()
                if document is None:
                    raise HTTPException(status_code=422, detail="Unknown source document")

                source_refs = dict(current["source_refs"] or {})
                source_refs["document"] = {
                    "id": document["id"],
                    "title": document["title"],
                    "url": document["document_url"],
                    "sha256": document["sha256"],
                    "retrieved_at": document["retrieved_at"].isoformat(),
                }
                signals = dict(current["signals"] or {})
                signals["document"] = True

                reason = (
                    f"City document confirms demolition of "
                    f"{values['units_demolished']} rental units"
                    + (
                        f" and {values['units_replaced']} replacement units"
                        if values["units_replaced"]
                        else ""
                    )
                    + f" ({document['title']})."
                )
                input_hash = hashlib.sha256(
                    f"level3|{document['sha256']}|{json_key(values)}".encode("utf-8")
                ).hexdigest()

                cursor.execute(
                    "update candidate_assessment set is_current = false "
                    "where application_id = %s and is_current",
                    (current["application_id"],),
                )
                cursor.execute(
                    "insert into candidate_assessment "
                    "(application_id, evidence_level, classification, reason, signals, "
                    " source_refs, input_hash, document_evidence_id) "
                    "values (%s, 3, 'documented_demolition_proposal', %s, %s, %s, %s, %s) "
                    "on conflict (application_id, input_hash) do nothing",
                    (
                        current["application_id"],
                        reason,
                        Jsonb(signals),
                        Jsonb(source_refs),
                        input_hash,
                        document["id"],
                    ),
                )
                cursor.execute(
                    "insert into review_record "
                    "(application_id, assessment_id, document_evidence_id, decision, "
                    " reviewer, note, values) "
                    "values (%s, %s, %s, 'confirmed', %s, %s, %s)",
                    (
                        current["application_id"],
                        assessment_id,
                        document["id"],
                        subject,
                        note.strip() or None,
                        Jsonb(values),
                    ),
                )
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse(f"/admin/candidate/{assessment_id}", status_code=303)


def json_key(values: dict) -> str:
    import json

    return json.dumps(values, sort_keys=True)


@router.post("/candidate/{assessment_id}/reject")
def reject(
    request: Request,
    assessment_id: int,
    note: str = Form(""),
    csrf: str = Form(""),
):
    subject = _guard_write(request)
    _check_csrf(request, csrf)

    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "select application_id from candidate_assessment where id = %s",
                (assessment_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Candidate not found")
            cursor.execute(
                "insert into review_record "
                "(application_id, assessment_id, decision, reviewer, note) "
                "values (%s, %s, 'rejected', %s, %s)",
                (row["application_id"], assessment_id, subject, note.strip() or None),
            )
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse("/admin", status_code=303)
