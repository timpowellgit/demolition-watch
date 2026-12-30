"""Versioned permit observations. An address match is never proof of replacement."""
from __future__ import annotations

import datetime as dt
import json
from urllib.parse import urlencode

from demolition_watch import config, register, tracking
from demolition_watch.sources import http

TABLES = {
    "active": "6d0229af-bc54-46de-9c2b-26759b01dd05",
    "cleared": "a96c0ba4-3026-402b-b09d-5b1268b8f810",
}
FIELDS = ("_id,PERMIT_NUM,REVISION_NUM,STREET_NUM,STREET_NAME,STREET_TYPE,"
          "STREET_DIRECTION,APPLICATION_DATE,ISSUED_DATE,STATUS,STRUCTURE_TYPE")
ENDPOINT = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/datastore_search?"


def fetch(table: str, kind: str) -> dict:
    params = dict(resource_id=TABLES[table], fields=FIELDS + (",COMPLETED_DATE" if table == "cleared" else ""),
                  filters=json.dumps({"PERMIT_TYPE": kind}), sort="_id asc", limit=16000)
    url = ENDPOINT + urlencode(params)
    rows = []
    while True:
        page = json.loads(http.get_bytes(url + (f"&offset={len(rows)}" if rows else ""), timeout=90, attempts=2))
        batch = page["result"]["records"]
        total = page["result"]["total"]
        if not page["success"] or not batch or total > 100000 or len(rows) + len(batch) > total:
            raise ValueError("Incomplete permit snapshot")
        rows.extend(batch)
        if len(rows) == total:
            break
    if len({r["_id"] for r in rows}) != len(rows):
        raise ValueError("Permit rows repeated")
    return dict(rows=rows, url=url, version=tracking.digest(rows), checked=dt.datetime.now(dt.UTC).isoformat())


def refresh() -> None:
    result = {}
    for table in TABLES:
        for kind in ("New Building", "Demolition Folder (DM)"):
            label = f"{kind} · {table}"
            try:
                result[label] = fetch(table, kind)
                print(label, len(result[label]["rows"]), flush=True)
            except (OSError, KeyError, RuntimeError, ValueError) as exc:
                print(f"::warning::Missing {label} ({type(exc).__name__})")
                result[label] = {"unavailable": True}
    config.DATA_DIR.mkdir(exist_ok=True, parents=True)
    (config.DATA_DIR / "permit-context.json").write_text(json.dumps(result), encoding="utf-8")


def index(wanted: set[str]) -> tuple[dict, dict]:
    path = config.DATA_DIR / "permit-context.json"
    sources, matches = {}, {}
    if not path.exists():
        return sources, matches
    for source, packet in json.loads(path.read_text()).items():
        sources[source] = {k: v for k, v in packet.items() if k != "rows"}
        for row in packet.get("rows", []):
            label = " ".join(str(row[k] or "").strip() for k in
                             ("STREET_NUM", "STREET_NAME", "STREET_TYPE", "STREET_DIRECTION"))
            keys = register.explicit_addresses(label)
            if len(keys) != 1 or not keys & wanted:
                continue
            address = keys.pop()
            if address.split()[0] != str(row["STREET_NUM"]).strip().upper():
                continue
            matches.setdefault(address, []).append(dict(
                source=source, address=address, number=row["PERMIT_NUM"], revision=row["REVISION_NUM"],
                status=row["STATUS"], filed=row["APPLICATION_DATE"], issued=row["ISSUED_DATE"],
                closed=row.get("COMPLETED_DATE"), structure=row["STRUCTURE_TYPE"]))
    return sources, matches


if __name__ == "__main__":
    refresh()
