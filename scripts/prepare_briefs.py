"""Build a public citation edition from structured document readings.

No database or review-queue access. Only the named public facts below are selected.
Check the resulting edition (including third-party attributions) before publication.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from urllib.parse import urlsplit
from pathlib import Path

from demolition_watch.web.briefs import key, validate, version
from scripts import address_points


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def select(item: dict, fields: str) -> dict:
    return {k: item[k] for k in fields.split() if k in item}


def addresses(value: str) -> list[str]:
    return [s.replace("ROEHAMOPTON", "ROEHAMPTON") for s in value.split(" | ") if s]


def citations(row: dict) -> list[dict]:
    result = []
    for field in ("source", "prior_source", "additional_source"):
        for url in row[field].split(" | "):
            if not url or url.endswith("/") or url in [i["url"] for i in result]:
                continue
            host = urlsplit(url).hostname
            label = "City record" if host and host.endswith(".toronto.ca") else "Source · " + str(host)
            prior = field == "prior_source"
            result.append(dict(url=url, checked=row["prior_checked"] if prior else row["reviewed"],
                               version=url.split("/")[-1],
                               locator=row["prior_locator"] if prior else label))
    return result


def build(root: Path, register: Path, proposals: Path, grades: Path) -> dict:
    reading = json.loads((root / "organizer/negotiation.json").read_text())
    reports = json.loads((root / "organizer/public-review.json").read_text())["claims"]
    market = json.loads((root / "organizer/rents.json").read_text())
    decisions = {key(r["rh_file_number"]): r for r in json.loads(register.read_text()) if r["counted"]}
    scopes = {key(r["rh"]): r for r in read(root / "collab/approvals.csv")}
    allowed = {r["rh"] for r in read(grades) if r["grade"] == "Council"}
    files = {}
    for r in reading["reviews"]:
        number = r["rh"]
        row = decisions[number]
        scope = scopes[number]
        if row["approval_date"] != r["decision"] or r["decision"] != scope["approval"]:
            raise ValueError(f"Decision date changed {number}")
        held = r["hold"] or number not in allowed
        terms = [] if held else [
            select(e, "url stage locator checked version terms") for e in r["evidence"]
            if e["stage"] in ("Council", "Amendment", "Staff")]
        files[number] = dict(
            signature=version(row), addresses=addresses(scope["scoped_keys"]),
            scope=scope["scope"], held=held, terms=terms, companies=[], reports=[],
            references=[select(e, "url stage locator checked version") for e in r["evidence"]
                        if e["stage"] in ("Council", "Amendment")],
        )
    for company in reading["companies"]:
        if not company["lead"] and company["rh"] not in {"22124230STE13RH", "23182311NNY08RH"}:
            files[company["rh"]]["companies"].append(select(company, "name role url version checked"))
    for report in reports:
        # Exclude uncorroborated forum, listing and brokerage reports, and avoid
        # identifying individual tenants through small relocation stories.
        host = urlsplit(report["url"]).hostname
        if host in {"www.reddit.com", "adresses.ca", "valery.ca", "bigcityrealty.ca",
                    "www.seymourrealestate.ca", "ourtouronto.com"} or report["label"] == "Resident":
            continue
        if report["stage"] == "Relocation" and report["rh"] in {"23195991STE13RH", "20209873ESC20RH"}:
            continue
        if report["rh"] in {"22124230STE13RH", "23182311NNY08RH"} and report["reviewer"] == "ownership":
            continue
        if report["rh"] in files and not report.get("hold") and report["reviewer"] in (
                "ownership", "assistance", "delivery"):
            files[report["rh"]]["reports"].append(select(
                report, "category label locator scope stage url value version checked observed delivered"))
    for note in reading["notes"]:
        entry = files[key(note["RH"])]
        if entry["held"]:
            continue
        entry["bedrooms"] = dict(
            mix={k: v for k, v in note.items() if k == "Studios" or "bedroom" in k},
            url=note["Staff report"], version=note["Staff report"].split("/")[-1],
            locator=note["Pages"], checked=note["Reviewed"], council=note["Council"], clause=note["Clause"])
    pins = {r["pin"]: r for r in read(root / "blind/pins.csv")}
    history = []
    for item in read(root / "collab/retrospective.csv"):
        pin = item["pin"]
        record = select(item, "pin stage scope rh decision_date document_count finding reviewed")
        record["site"] = item["site"].replace("ROEHAMOPTON", "ROEHAMPTON").removesuffix(", TORONTO")
        record["addresses"] = addresses(pins[pin]["keys"])
        record["citations"] = citations(item)
        if item["stage"] in ("Hearing", "Amendment"):
            # Dates are live Clerk data. Do not reprint a frozen registration deadline.
            record["finding"] = re.split(r"noon (?:Dec|Jan) \d+\. ", item["finding"])[-1]
        history.append(record)

    # The proposal file contains separately sourced public editorial summaries only.
    editorial = json.loads(proposals.read_text())
    proposals, leads = editorial["proposals"], editorial["leads"]
    for update in editorial.get("report_updates", []):
        group = files[update["rh"]]["reports"]
        group[:] = [r for r in group if r["label"] != "136 Kingston · project-wide stock"]
        group.append(select(update, "category stage label scope value delivered locator checked version url"))
    for entry in history:
        correction = editorial["updates"].get(entry["pin"])
        if correction:
            entry.update(select(correction, "finding reviewed document_count scope rh"))
            entry["citations"] = correction["citations"] + entry["citations"]
        if entry["scope"] == "Site only":
            entry.update(stage="Site match only", document_count="")
        if entry["pin"] == "41":
            for citation in entry["citations"]:
                if "251432.pdf" in citation["url"]:
                    citation["locator"] = "Owner settlement offer, pp. 1–2"
        if not entry["citations"]:
            raise ValueError("Missing historical citation")
    for entry in proposals + leads:
        if set(entry) - set("rh planning site addresses existing replacements date finding citations mix".split()):
            raise ValueError("Unexpected proposal field")
        if not entry["citations"] or not all(set(ref) == {"url", "checked", "version", "locator"}
                                             for ref in entry["citations"]):
            raise ValueError("Missing proposal citation")
    wanted = {s for row in [*history, *files.values(), *proposals, *leads] for s in row["addresses"]}
    points = root / "points.csv"
    with points.open(encoding="utf-8-sig") as handle:
        geo = address_points.lookup(csv.DictReader(handle), wanted)
    with points.open("rb") as handle:
        point_version = hashlib.file_digest(handle, "sha256").hexdigest()
    result = dict(
        schema=1, extractor="Demolition Watch · AI-assisted document readings v1",
        register=select(reading["register"], "url retrieved version"), files=files,
        history=history, proposals=proposals, leads=leads, points=geo,
        geocoder=dict(url=address_points.INFO, version=point_version),
        market=select(market, "date quarter checked url source version rents"))
    validate(result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    for arg in ("evidence", "register", "proposals", "grades", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    result = build(args.evidence, args.register, args.proposals, args.grades)
    raw = json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    args.output.write_bytes(raw)
    print("sha256", hashlib.sha256(raw).hexdigest(), "files", len(result["files"]),
          "history", len(result["history"]), "points", len(result["points"]))


if __name__ == "__main__":
    main()
