"""Public document index. Never read review queues, drafts or user accounts."""
from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urlsplit

from demolition_watch import config

EDITION = "toronto-2026-12-30"
SHA256 = "84f679c92931451e1ca95c624b402a7a8cf693eb8aa77c15cd82b9c7fa5765e4"
REGISTER = "https://open.toronto.ca/dataset/demolition-and-replacement-of-rental-housing-units/"
HISTORY = "https://www.nodemovictions.ca/who-we-are"
TERMS = {
    "assistance": "Moving and rent assistance", "return": "Returning home",
    "affordability": "Rent limits", "size": "Unit size and bedrooms",
    "timing": "Timing and occupancy", "parking": "Parking", "laundry": "Laundry",
    "air": "Cooling", "storage": "Storage", "amenities": "Common spaces", "other": "Other conditions",
}


def key(value: str | None) -> str:
    return re.sub("[^A-Z0-9]", "", (value or "").upper())


def version(record: dict) -> str:
    """Invalidate document joins after a scope, count, report or decision change.
    Permit updates are separate observations and do not revise Council terms.
    """
    fields = ("rh_file_number", "rental_address", "ibms_address", "approval_date",
              "staff_report_url", "amending_staff_report_url", "units_demolished",
              "units_replaced", "approval_type", "units_demolished_affordable",
              "units_replaced_affordable", "units_demolished_mid_range", "units_replaced_mid_range",
              "units_demolished_high_end", "units_replaced_high_end")
    return hashlib.sha256(json.dumps([record.get(k) for k in fields], default=str).encode()).hexdigest()


def validate(edition: dict) -> None:
    def walk(value):
        if isinstance(value, dict):
            for field, item in value.items():
                if field == "url":
                    u = urlsplit(item)
                    if u.scheme not in ("http", "https") or not u.hostname or u.username or any(c.isspace() for c in item):
                        raise ValueError(f"Invalid citation {item!r}")
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and re.search(r"\S+@\w+\.\w+|\b\d{3}[- ]\d{3}[- ]\d{4}\b", value):
            raise ValueError("Review possible personal information")
    walk(edition)
    if not edition["files"] or not edition["history"] or not edition["proposals"]:
        raise ValueError("Incomplete document index")
    for number, file in edition["files"].items():
        if not number or number != key(number) or file["held"] and file["terms"]:
            raise ValueError("Ambiguous or disputed terms")
        for item in file["terms"] + file["companies"] + file["reports"]:
            if not all(item.get(k) for k in ("url", "version", "checked")):
                raise ValueError(f"Missing document reference {number}")
            if item.get("hold"):
                raise ValueError("Unresolved report")


def load(required: bool = False) -> dict | None:
    path = config.DATA_DIR / (EDITION + ".json")
    if not path.exists() and not required:
        return None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Wrong public document edition")
    data = json.loads(raw)
    validate(data)
    return data


def public_events(conn, properties: list[dict], since: str) -> list[dict]:
    """One entry per City event, even when several properties link to it."""
    listings = {}
    for row in properties:
        if row.get("municipality") == "toronto":
            for app in row["applications"]:
                if app["level"] >= 2 and app.get("number"):
                    listings.setdefault(app["number"], []).append((row, app))
    if not listings:
        return []
    with conn.cursor() as cursor:
        cursor.execute("""
            select a.application_number, e.detected_at, e.event_type,
                   case when e.event_type='status_changed' then e.old_value end as before,
                   case when e.event_type='status_changed' then e.new_value end as after
            from application_event e join application a on a.id=e.application_id
            where e.event_type in ('application_first_seen','status_changed','description_changed')
              and a.application_number=any(%s) and e.detected_at >= %s::date
            order by e.detected_at desc, e.id desc
        """, (list(listings), since))
        events = cursor.fetchall()
    conn.rollback()
    result = []
    for event in events:
        rows = sorted(listings[event["application_number"]], key=lambda x: x[0]["display_address"])
        row, app = rows[0]
        # Historic backfills aren't new applications.
        if event["event_type"] == "application_first_seen" and (app.get("submitted") or "") < since:
            continue
        result.append(dict(number=app["number"], filed=app["submitted"], change=event["event_type"],
                           before=event["before"], after=event["after"], status=app["status"],
                           seen=event["detected_at"].isoformat(), url=row["url"],
                           addresses=[r["display_address"] for r, _ in rows]))
    return result


def document_links(record: dict) -> list[dict]:
    return [dict(url=record[field], locator=label) for field, label in (
        ("staff_report_url", "Staff report"), ("amending_staff_report_url", "Amending report"))
        if (record.get(field) or "").startswith(("http://", "https://"))]


def scope_decisions(edition: dict, records: list[dict]) -> None:
    """Keep register wording as evidence but never infer removal at a site alias."""
    for row in records:
        number = key(row["rh_file_number"])
        file = edition["files"].get(number)
        if not row["counted"]:
            continue
        if file and file["signature"] == version(row):
            allowed = file["addresses"]
            conflict = file["held"]
        else:
            # Unreviewed or changed decisions are still searchable as files.
            allowed = []
            conflict = False
        if set(allowed) != set(row["addresses"]) or conflict:
            row["check"] = dict(allowed=allowed, conflict=conflict)
            row["project_addresses"] = sorted(set(row["project_addresses"]) | set(row["addresses"]))
            row["addresses"] = list(allowed)


def rental_label(row: dict) -> str:
    """A City's project label can include properties retained by the decision."""
    label = row.get("rental_address") or row.get("ibms_address") or row["rh_file_number"]
    limits = (row.get("check") or {}).get("allowed")
    if limits is None:
        return label
    if not limits:
        return f"{label} · rental addresses under review"
    return ", ".join(address.title() for address in limits)


def scope_property(row: dict, detail: dict, related: list[dict]) -> None:
    """Give the property page and the original planning map the same exact joins."""
    if row.get("municipality") != "toronto":
        return
    detail["approvals"] = [item["record"] for item in related if item["category"] == "approval"]
    row["approved"] = bool(detail["approvals"])
    row["level"] = detail["level"] = (3 if row["approved"] else
        max((a["level"] for a in row["applications"]), default=0))


def hearing_aliases(edition: dict, meetings: list[dict]) -> None:
    """Add searchable street numbers only for the exact notice and rental file.

    Preserve the Clerk's original address list. Never fill in intermediate
    numbers by expanding a street range or carrying forward a different notice.
    """
    addresses, scope = {}, {}
    for row in edition["history"]:
        if row["scope"] == "notice" and row.get("rh"):
            for ref in row["citations"]:
                match = (key(row["rh"]), ref["url"])
                addresses.setdefault(match, set()).update(row["addresses"])
                if row.get("finding"):
                    scope.setdefault(match, set()).add(row["finding"])
    for meeting in meetings:
        if meeting["kind"] != "Rental demolition public meeting":
            continue
        matches = {address for number in meeting.get("files", [])
                   for address in addresses.get((key(number), meeting["url"]), ())}
        if matches:
            meeting["reviewed_addresses"] = sorted(matches)
            meeting["scope_notes"] = sorted({note for number in meeting["files"]
                                             for note in scope.get((key(number), meeting["url"]), ())})


def assemble(edition: dict, records: list[dict], context: dict, meetings: list[dict],
             properties: list[dict], today) -> dict:
    """Join by exact file and version. Never join reviews by a neighbouring address."""
    import datetime as dt
    from demolition_watch.web import progress

    recent = (today - dt.timedelta(days=365)).isoformat()
    check = (today - dt.timedelta(days=90)).isoformat()
    cases, approved, history = {}, {}, []
    planning, links = {}, {}
    for row in properties:
        if row.get("municipality") != "toronto":
            continue
        for item in row["applications"]:
            number = key(item.get("number"))
            if number:
                planning[number] = item
                links.setdefault(number, row["url"])

    def add(identifier, category, site, addresses, rh, date, **fields):
        if not identifier or identifier in cases:
            raise ValueError("Missing or duplicate case identifier")
        case = dict(id=identifier, site=site, category=category, addresses=addresses, rh=rh,
                    date=date, url="/building/" + identifier.lower(), **fields)
        cases[identifier] = case
        return case

    for row in records:
        if not row["counted"]:
            continue
        number = key(row["rh_file_number"])
        reading = edition["files"].get(number)
        changed = bool(reading and reading["signature"] != version(row))
        if changed:
            reading = None
        date = str(row["approval_date"] or "")
        approved[number] = add(
            number, "approval", rental_label(row),
            reading["addresses"] if reading else [], row["rh_file_number"], date,
            existing=row["units_demolished"], replacements=row["units_replaced"],
            record=row, reading=reading, changed=changed, citations=document_links(row),
            status="Approval on file", archive=date < recent)
    for item in edition["history"]:
        number = key(item["rh"])
        linked = approved.get(number) if item["scope"] == "decision" else None
        if linked:
            linked.setdefault("pins", []).append(item["pin"])
        partial = bool(linked and set(item["addresses"]) - set(linked["addresses"]))
        # Site-wide and partial matches remain separate, even with the same RH number.
        entry = add("map-" + item["pin"], "history", item["site"], item["addresses"],
                    item["rh"], item["decision_date"], history=item, archive=True,
                    status=("Site match only" if item["scope"] == "Site only" else
                            "Wider site · check rental addresses" if partial else item["stage"]),
                    linked=linked["url"] if linked else None, citations=item["citations"])
        history.append(entry)
    for item in edition["proposals"] + edition.get("leads", []):
        number = key(item.get("rh")) or key(item["planning"])
        if number in approved:
            continue
        plan = key(item["planning"])
        app = planning.get(plan)
        ended = (app or {}).get("status") in ("Closed", "Withdrawn", "Refused", "Inactive", "Appeal Dismissed")
        stale = item["date"] < check or ended
        lead = not item.get("rh")
        add(number, "lead" if lead else "proposal", item["site"], item["addresses"],
            item.get("rh"), item["date"], proposal=item, application=app,
            application_url=links.get(plan), pipeline=context["pipeline"].get(plan),
            existing=item.get("existing"), replacements=item.get("replacements"), archive=stale and not lead,
            status="Lead · check current plan" if lead else "Recheck needed" if stale else "Proposal on file",
            citations=item["citations"])

    by_number = {}
    for case in cases.values():
        if case["rh"] and case.get("history", {}).get("scope") != "Site only":
            by_number.setdefault(key(case["rh"]), []).append(case)
    for meeting in meetings:
        if meeting["kind"] != "Rental demolition public meeting":
            continue
        for ref in meeting.get("files", []):
            number = key(ref)
            if not number:
                continue
            if number not in by_number:
                by_number[number] = [add("notice-" + number, "notice", meeting["address"], [],
                                          ref, meeting["published"], archive=False,
                                          status="Meeting notice", citations=[])]
            for case in by_number[number]:
                case.setdefault("meetings", []).append(meeting)
    wanted = {address for case in cases.values() for address in case["addresses"]}
    sources, permits = progress.index(wanted)
    features = []
    for case in cases.values():
        reading = case.get("reading") or {}
        reports = reading.get("reports", [])
        case["delivery"] = [r for r in reports if r["category"] == "Delivery"]
        case["returns"] = any(r["stage"] == "Reported returns" for r in case["delivery"])
        case["built"] = any(r.get("delivered") is not None for r in case["delivery"])
        case["comparable"] = any(r["stage"] == "Council" and r["terms"] for r in reading.get("terms", []))
        case["companies"] = [r for r in reports if r["category"] in ("Developer", "Owner", "Affiliate")]
        case["assistance"] = [r for r in reports if r not in case["delivery"] and r not in case["companies"]]
        case["permits"] = sorted([p for address in case["addresses"] for p in permits.get(address, [])
                                  if p["filed"] and (not case["date"] or p["filed"][:4] >= case["date"][:4])],
                                 key=lambda p: p["filed"], reverse=True)
        if case["category"] == "history" and not case.get("meetings") and case["status"] in ("Amendment", "Hearing"):
            case["status"] = "Past notice · check outcome"
        case["show_hearing"] = bool(case.get("meetings") and not case.get("linked"))
        case["recent"] = case["show_hearing"] or (not case["archive"] and case["category"] != "lead")
        case["mapped"] = False
        for address in case["addresses"]:
            point = edition["points"].get(address)
            if not point:
                continue
            case["mapped"] = True
            features.append(dict(
                type="Feature", geometry=dict(type="Point", coordinates=[point["lon"], point["lat"]]),
                properties=dict(address=address, label=case["status"], url=case["url"], id=case["id"],
                                category=case["category"], archive=case["archive"], meeting=case["show_hearing"],
                                municipalAddressId=point["id"], pointType=point["type"])))
    return dict(cases=list(cases.values()), history=history, approvals=list(approved.values()),
                sources=sources, features=dict(type="FeatureCollection", features=features))


def publish(conn, edition: dict, records: list[dict], rows: list[dict], context: dict,
            upcoming: list[dict], today, env, render, write, status: dict) -> tuple[dict, list]:
    import datetime as dt
    from collections import defaultdict
    from demolition_watch.web.export import _json

    result = assemble(edition, records, context, upcoming, rows, today)
    cases, approvals = result["cases"], result["approvals"]
    proposals = [c for c in cases if c["category"] == "proposal" and not c["archive"]]
    leads = [c for c in cases if c["category"] == "lead"]
    since = (today - dt.timedelta(days=90)).isoformat()
    events = public_events(conn, rows, since)
    counts = dict(approvals=len(approvals), proposals=len(proposals),
                  proposed=sum(c["existing"] for c in proposals), historical=len(result["history"]),
                  comparable=sum(c["comparable"] for c in approvals), returned=sum(c["returns"] for c in approvals),
                  delivered=sum(c["built"] for c in approvals), changes=len(events),
                  revised=sum(c["changed"] for c in approvals))
    status["briefs"] = dict(counts, edition=EDITION, sha256=SHA256,
                            permit_sources=result["sources"], reviewed=edition["register"]["retrieved"])
    env.globals.update(rental_label=rental_label, scoped_files={c["rh"]: c["record"] for c in approvals}, briefs=counts, terms=TERMS, market=edition["market"], register_url=REGISTER,
                       history_url=HISTORY, references=result["sources"], reviewed=edition["register"]["retrieved"],
                       file_urls={c["rh"]: c["url"] for c in approvals}, proposals=proposals, leads=leads)
    by_address = defaultdict(list)
    pages = []
    index = []
    for case in cases:
        for address in case["addresses"]:
            by_address[address].append(case)
        render(case["url"][1:] + ".html", "building.html", case=case)
        pages.append(case["url"])
        orgs = [c["label"] for c in case["companies"]]
        orgs.extend(r["name"] for r in (case.get("reading") or {}).get("companies", []))
        index.append(dict(display_address=case["site"], aliases=case["addresses"], url=case["url"],
                          restricted=bool((case.get("record") or {}).get("check")),
                          scope_note=(case.get("history") or {}).get("finding"),
                          file=case["rh"] or "", plan=case.get("proposal", {}).get("planning", ""),
                          companies=sorted(set(orgs)), status=case["status"], category=case["category"],
                          date=case["date"]))
    for path in ["buildings", "compare", "outcomes", "updates"]:
        render(path + ".html", path + ".html", cases=cases, approvals=approvals,
               events=events, hearings=upcoming, since=since, history=result["history"])
        pages.append("/" + path)
    write("public/buildings.json", _json(index))
    write("public/case-map.json", _json(result["features"]))
    write("public/updates.json", _json(dict(since=since, events=events, meetings=upcoming)))
    write("public/cases.json", _json(dict(
        generated=status["generated_at"], register=REGISTER, edition=EDITION, checksum=SHA256,
        source_checks=status["sources"], context=context["sources"], permit_sources=result["sources"],
        market=edition["market"], extractor=edition["extractor"], cases=cases)))
    write("public/comparisons.json", _json([dict(
        id=c["id"], site=c["site"], date=c["date"], url=c["url"],
        existing=c["existing"], replacements=c["replacements"], terms=c["reading"]["terms"],
        assistance=c["assistance"], bedrooms=c["reading"].get("bedrooms"))
        for c in approvals if c["comparable"]]))
    return by_address, pages
