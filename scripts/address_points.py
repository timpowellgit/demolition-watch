"""Resolve Toronto map coordinates using only unambiguous municipal address points."""
from __future__ import annotations

import json
import re

from demolition_watch import register

POINTS = ("https://ckan0.cf.opendata.inter.prod-toronto.ca/dataset/abedd8bc-e3dd-4d45-8e69-79165a76e4fa/"
          "resource/64d4e54b-738f-4cd9-a9e7-8050fac8a52f/download/address-points-4326.csv")
INFO = "https://open.toronto.ca/dataset/address-points-municipal-toronto-one-address-repository/"


def lookup(rows, wanted: set[str]) -> dict:
    found = {}
    blocked = set()
    numbers = {key.split(" ")[0] for key in wanted}
    for row in rows:
        number = row["ADDRESS_NUMBER"].upper()
        if (row["MAINT_STAGE"] != "REGULAR" or number not in numbers or
                not re.fullmatch(r"\d+[A-Z]?", number)):
            continue
        names = register.ordered_addresses(row["ADDRESS_FULL"])
        if len(names) != 1 or names[0] not in wanted or names[0].split(" ")[0] != number:
            continue
        key = names[0]
        geometry = json.loads(row["geometry"] or "null") or {}
        coords = geometry.get("coordinates")
        if geometry.get("type") == "MultiPoint" and coords and len(coords) == 1:
            coords = coords[0]
        if (geometry.get("type") not in {"MultiPoint", "Point"} or not coords or len(coords) != 2
                or not all(isinstance(v, (int, float)) for v in coords)
                or not (-79.7 < coords[0] < -79.05 and 43.55 < coords[1] < 43.9)
                or not row["ADDRESS_ID"] or not row["ADDRESS_POINT_ID"]):
            blocked.add(key)
            continue
        item = dict(id=row["ADDRESS_ID"], point=row["ADDRESS_POINT_ID"],
                    type=row["ADDRESS_CLASS_DESC"], lon=coords[0], lat=coords[1])
        if key in found and found[key] != item:
            blocked.add(key)
        found[key] = item
    return {k: v for k, v in found.items() if k not in blocked}
