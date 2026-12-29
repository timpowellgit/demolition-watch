"""Versioned public observations. A planning milestone never upgrades evidence."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from zoneinfo import ZoneInfo

from demolition_watch import config
from demolition_watch.ingest.loaders import _street_address
from demolition_watch.ingest.store import normalise_application_number
from demolition_watch.sources import catalog, fetch

PIPELINE = "https://open.toronto.ca/dataset/development-pipeline/"
RESOURCE = "7aad5dbd-a769-4bd5-b5d2-f9bb605b6bf9"
CONSULTATIONS = catalog.DATASETS["development_applications"].url
TORONTO = ZoneInfo("America/Toronto")


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def planning(rows: list[dict], source: str) -> dict:
    """Project only public fields. Retain distinct disagreeing stages."""
    if not rows:
        raise ValueError("Empty context feed")
    data = {}
    for row in rows:
        if source == "pipeline":
            key = normalise_application_number(row["Application Number"])
            stage = (row["Pipeline Status"] or "").strip()
            if key and stage:
                data.setdefault(key, set()).add(stage)
        elif source == "consultations":
            key = normalise_application_number(row["APPLICATION#"])
            date = (row["COMMUNITY_MEETING_DATE"] or "")[:10]
            if key and date:
                dt.date.fromisoformat(date)
                time = (row["COMMUNITY_MEETING_TIME"] or "").strip()
                data.setdefault(key, set()).add((date, time, _street_address(row)))
        else:
            raise ValueError(source)
    if not data:
        raise ValueError("Missing planning context. Check source schema.")
    return {k: sorted(v) for k, v in data.items()}


def context() -> dict:
    path = config.DATA_DIR / "toronto-public.json"
    if not path.exists():
        if os.getenv("GITHUB_ACTIONS") == "true":
            raise ValueError("Missing public City notices. Run python -m demolition_watch.tracking")
        return {"pipeline": {}, "consultations": {}, "notices": [], "sources": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def calendar(data: dict, today: dt.date) -> list[dict]:
    items = []
    manual = {row["url"]: row for row in data["notices"]}
    posts = data.get("clerk", {}).values()
    cancellations = [(normalise_application_number(f), post["published"])
                     for post in posts if post.get("cancelled") for f in post["files"]]
    for row in posts:
        if not row["date"] or row.get("cancelled") or any(
                normalise_application_number(f) == key and row["published"] <= published
                for key, published in cancellations for f in row["files"]):
            continue
        items.append(dict(row, kind="Rental demolition public meeting",
                          address=row["title"].split(" - ")[-1], file=", ".join(row["files"]),
                          observed=data["sources"]["clerk"]["observed"][:10],
                          checked=row["url"] in manual and manual[row["url"]]["date"] == row["date"]
                          and manual[row["url"]]["time"] == row["time"]))
    if "clerk" not in data:
        items.extend(dict(row, kind="Rental demolition public meeting") for row in manual.values())
    for key, entries in data["consultations"].items():
        combined = {}
        for date, time, address in entries:
            combined.setdefault((date, time), []).append(address)
        for (date, time), addresses in combined.items():
            items.append(dict(date=date, time=time, address=", ".join(addresses), file=key,
                              url=CONSULTATIONS, kind="Planning consultation",
                              observed=data["sources"]["consultations"]["observed"][:10]))
    return sorted((item for item in items if dt.date.fromisoformat(item["date"]) >= today),
                  key=lambda item: (item["date"], item["time"], item["file"]))


def refresh() -> None:
    """Project City records onto the build runner without writing to the hosted DB."""
    from demolition_watch import notices
    from demolition_watch.sources import http

    raw = http.get_bytes(notices.FEED, attempts=2, timeout=300)
    result = {
        "clerk": notices.extract_feed(raw),
        "notices": [], "pipeline": {}, "consultations": {},
        "sources": {"clerk": {"observed": dt.datetime.now(dt.UTC).isoformat(), "url": notices.FEED,
                              "version": "v2:" + hashlib.sha256(raw).hexdigest()}},
    }
    for key, resource, url in (("consultations", catalog.CKAN_RESOURCES["development_applications"], CONSULTATIONS),
                               ("pipeline", RESOURCE, PIPELINE)):
        rows = fetch._datastore_rows(resource)
        result[key] = planning(rows, key)
        result["sources"][key] = {"observed": dt.datetime.now(dt.UTC).isoformat(),
                                  "url": url, "version": digest(rows)}
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (config.DATA_DIR / "toronto-public.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    refresh()
