"""Shared template environment and presentation helpers."""

from __future__ import annotations

import datetime
import pathlib
import re

from fastapi.templating import Jinja2Templates

from demolition_watch import __version__, config

BASE_DIR = pathlib.Path(__file__).resolve().parent

LEVEL_NAMES = {
    1: "Application detected",
    2: "Possible rental displacement",
    3: "Documented demolition proposal",
}
LEVEL_SHORT = {
    1: "Application",
    2: "Possible displacement",
    3: "Documented proposal",
}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def slugify(value: str, max_length: int = 80) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    if len(text) > max_length:
        cut = text[:max_length].rsplit("-", 1)[0]
        text = cut or text[:max_length]
    return text.rstrip("-") or "property"


def format_date(value) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        try:
            value = datetime.date.fromisoformat(value[:10])
        except ValueError:
            return value
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def format_datetime(value) -> str:
    if not value:
        return ""
    return f"{format_date(value)} at {value:%H:%M} UTC"


def format_number(value) -> str:
    if value is None:
        return "—"
    return f"{int(value):,}"


def signals_list(signals: dict | None) -> list[str]:
    if not signals:
        return []
    labels = []
    if signals.get("rentsafe"):
        labels.append("Registered rental building (RentSafeTO)")
    if signals.get("subsidized"):
        labels.append("Subsidized housing listing")
    if signals.get("multi_unit_permit"):
        labels.append("Multi-unit building permit on record")
    if signals.get("rental_language"):
        labels.append("Description refers to rental housing")
    if signals.get("redevelopment_language"):
        labels.append("Description refers to demolition or redevelopment")
    if signals.get("residential_rezoning"):
        labels.append("Residential rezoning")
    elif signals.get("residential_proposal"):
        labels.append("Proposes a residential building")
    if signals.get("document"):
        labels.append("Verified source document on file")
    return labels


templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.filters["date"] = format_date
templates.env.filters["datetime"] = format_datetime
templates.env.filters["number"] = format_number
templates.env.filters["slug"] = slugify
templates.env.globals["level_name"] = lambda level: LEVEL_NAMES.get(level, "")
templates.env.globals["level_short"] = lambda level: LEVEL_SHORT.get(level, "")
templates.env.globals["signals_list"] = signals_list
templates.env.globals["version"] = __version__
templates.env.globals["site_url"] = config.SITE_URL
templates.env.globals["email_enabled"] = config.EMAIL_ENABLED
templates.env.globals["preview"] = config.PREVIEW
templates.env.globals["maps_key"] = config.GOOGLE_MAPS_KEY
