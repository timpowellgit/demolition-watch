"""Interpret the City's RH register separately from broad candidate matching."""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit

FIRST = "Date the Rental Demolition Permit was Issued"
SECOND = "Date the 2nd Rental Demolition Permit was Issued"
WORDS = dict(zip("STREET AVENUE BOULEVARD DRIVE ROAD COURT CRESCENT PLACE TRAIL SQUARE WEST EAST NORTH SOUTH".split(),
                 "ST AVE BLVD DR RD CRT CRES PL TRL SQ W E N S".split()))


def ordered_addresses(text: str | None) -> list[str]:
    """Only numbers actually written, including range endpoints. Preserve side and suffix."""
    result = {}
    pending = []
    text = (text or "").upper().replace(".", " ")
    text = re.sub(r"(\d)\s*(?:1/2|½)(?=\s|$)", r"\1½", text)
    # A stray encoding marker follows a direction in one register entry.
    text = re.sub(r"\b(WEST|EAST|NORTH|SOUTH)Â\s*$", r"\1", text)
    text = re.sub(r"(\d) ([A-Z])(?=\s*[-–]\s*\d)", r"\1\2", text)
    text = re.sub(r"([-–]\s*\d+) ([A-Z])(?=\s+[A-Z])", r"\1\2", text)
    for part in re.split(r"[,;&()]|\bAND\b", text):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"(\d+[A-Z½]?)(?:\s*(?:[-–]|TO)\s*(\d+[A-Z½]?))?(?:\s+((?:[A-Z]|\d+(?:ST|ND|RD|TH) )[A-Z '’-]*))?", part)
        if not match:
            pending.clear()
            continue
        low, high, street = match.groups()
        pending.append(low)
        if high:
            pending.append(high)
        if street:
            name = " ".join(WORDS.get(word, word) for word in street.split())
            result.update(dict.fromkeys(f"{number} {name}" for number in pending))
            pending.clear()
    return list(result)


def explicit_addresses(text: str | None) -> set[str]:
    return set(ordered_addresses(text))


def permit_date(value: str | None) -> dt.date | None:
    for fmt in ("%m/%d/%Y", "%d-%b-%y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def is_demolition(row: dict) -> bool:
    return (row.get("approval_type") or "").strip().lower().startswith("demolition")


def matches(address: str, row: dict) -> bool:
    """A project anchor may be commercial. Require the rental address itself."""
    keys = explicit_addresses(address)
    return bool(keys) and keys <= explicit_addresses(row.get("rental_address"))


def prepare(row: dict) -> dict:
    # Legacy loads have ISO-only parsed dates. Read the preserved raw observations too.
    raw = row.get("raw") or {}
    row["check_bands"] = False
    for measure in ("units_demolished", "units_replaced"):
        bands = [row.get(measure + suffix) for suffix in ("_affordable", "_mid_range", "_high_end")]
        if None in bands or row.get(measure) != sum(bands):
            row["check_bands"] = True
    for key, field in [(FIRST, "demolition_permit_issued"), (SECOND, "second_demolition_permit_issued")]:
        row[field] = row.get(field) or permit_date(raw.get(key))
    for key in ("staff_report_url", "amending_staff_report_url"):
        try:
            url = urlsplit(row.get(key) or "")
            if url.netloc in {"www.toronto.ca", "secure.toronto.ca"} and url.scheme in ("http", "https"):
                row[key] = url._replace(scheme="https").geturl()
            else:
                row[key] = None
        except ValueError:
            row[key] = None
    return row


def decisions(rows: list[dict]) -> list[dict]:
    """Newest first. Collapse only identical observations other than their source row id."""
    seen = set()
    unique = []
    for row in rows:
        raw = row.get("raw")
        key = tuple(sorted((k, str(v)) for k, v in raw.items() if k != "_id")) if raw else row["id"]
        if key not in seen:
            unique.append(prepare(row))
            seen.add(key)
    return unique


def dashboard(rows: list[dict]) -> dict:
    records = decisions(rows)
    counted = set()
    totals = Counter()
    years = defaultdict(Counter)
    wards = defaultdict(Counter)
    for row in records:
        file = "".join((row["rh_file_number"] or "").upper().split()) or row["id"]
        row["anchor"] = "decision-" + re.sub(r"[^a-z0-9]", "", str(file).lower()) + "-" + str(row["approval_date"])
        row["counted"] = is_demolition(row) and file not in counted
        if not row["counted"]:
            continue
        counted.add(file)
        if row["check_bands"]:
            totals["check_bands"] += 1
        date = row["approval_date"]
        for group in (totals, years[date.year] if date else None, wards[row["ward"]] if row["ward"] else None):
            if group is None:
                continue
            group["projects"] += 1
            for measure in ("demolished", "replaced"):
                for band in ("", "_affordable", "_mid_range", "_high_end"):
                    group[measure + band.replace("_range", "").replace("_end", "")] += (
                        row["units_" + measure + band] or 0
                    )
    return {
        "records": records, "totals": totals,
        "years": [dict(year=y, **years[y]) for y in sorted(years)],
        "wards": [dict(ward=w, **wards[w]) for w in sorted(wards, key=lambda k: -wards[k]["demolished"])[:12]],
    }
