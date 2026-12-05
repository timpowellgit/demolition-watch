"""Address subscriptions with double opt-in."""

from __future__ import annotations

import secrets

import psycopg
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from psycopg.rows import dict_row

from demolition_watch import config
from demolition_watch.notify import mailer

router = APIRouter()


def _connect() -> psycopg.Connection:
    return psycopg.connect(
        config.APP_DATABASE_URL, row_factory=dict_row
    )


def _disabled() -> HTMLResponse:
    return HTMLResponse(
        "<p>Email alerts are not available yet. This copy of the site is read-only.</p>",
        status_code=503,
    )


@router.post("/subscribe")
def subscribe(request: Request, email: str = Form(...), property_id: int = Form(...)):
    if not config.EMAIL_ENABLED:
        return _disabled()
    address = email.strip().lower()
    if "@" not in address or len(address) > 254:
        return RedirectResponse(
            url=f"/property/{property_id}/?subscribed=invalid", status_code=303
        )
    if request.query_params.get("website"):
        # Honeypot filled: accept silently, do nothing.
        return RedirectResponse(url=f"/property/{property_id}/", status_code=303)

    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "select id, confirmed_at from subscriber "
                "where lower(email) = %s and property_id = %s",
                (address, property_id),
            )
            existing = cursor.fetchone()
            if existing and existing["confirmed_at"]:
                return RedirectResponse(
                    url=f"/property/{property_id}/?subscribed=already", status_code=303
                )
            token = existing and None or secrets.token_urlsafe(32)
            if existing:
                cursor.execute(
                    "update subscriber set confirm_token = coalesce(confirm_token, %s) "
                    "where id = %s returning confirm_token",
                    (token, existing["id"]),
                )
                confirm_token = cursor.fetchone()["confirm_token"]
            else:
                cursor.execute(
                    "insert into subscriber (email, property_id, confirm_token, "
                    "unsubscribe_token) values (%s, %s, %s, %s) "
                    "returning confirm_token",
                    (address, property_id, token, secrets.token_urlsafe(32)),
                )
                confirm_token = cursor.fetchone()["confirm_token"]

            cursor.execute(
                "select display_address from property where id = %s", (property_id,)
            )
            row = cursor.fetchone()
        conn.commit()
    finally:
        conn.close()

    if row is None:
        return RedirectResponse(url="/", status_code=303)

    link = f"{config.SITE_URL}/subscribe/confirm?token={confirm_token}"
    mailer.send(
        address,
        "Confirm your Demolition Watch alerts",
        "Someone asked to receive updates about development applications at\n"
        f"{row['display_address']}.\n\n"
        f"Confirm this address: {link}\n\n"
        "If this was not you, ignore this message; nothing will be sent.\n\n"
        "Demolition Watch is an independent project. An application is not an\n"
        "approval, an eviction notice, or an obligation to leave.\n",
    )
    return RedirectResponse(url=f"/property/{property_id}/?subscribed=sent", status_code=303)


@router.get("/subscribe/confirm", response_class=HTMLResponse)
def confirm(token: str):
    if not config.EMAIL_ENABLED:
        return _disabled()
    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "update subscriber set confirmed_at = coalesce(confirmed_at, now()) "
                "where confirm_token = %s returning property_id",
                (token,),
            )
            row = cursor.fetchone()
        conn.commit()
    finally:
        conn.close()
    if row is None:
        return HTMLResponse("<p>That confirmation link is not valid.</p>", status_code=404)
    return RedirectResponse(url=f"/property/{row['property_id']}/?subscribed=confirmed", status_code=303)


@router.get("/unsubscribe", response_class=HTMLResponse)
def unsubscribe(token: str):
    conn = _connect()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "update subscriber set unsubscribed_at = now() "
                "where unsubscribe_token = %s returning property_id",
                (token,),
            )
            row = cursor.fetchone()
        conn.commit()
    finally:
        conn.close()
    if row is None:
        return HTMLResponse("<p>That unsubscribe link is not valid.</p>", status_code=404)
    return HTMLResponse(
        "<p>You will not receive further messages for that address.</p>"
    )
