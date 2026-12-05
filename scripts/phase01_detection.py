#!/usr/bin/env python3
"""Phase 0.1: how well can we detect rental demolitions from public data?

This script answers the questions the Phase 0 review raised:

1. How much recall does a RentSafeTO-only filter actually have?
2. Do building permits, text or "review every residential rezoning" do better?
3. How many candidates per year does each strategy produce?
4. How early is the signal relative to Council approval?
5. What can be published from the approved-demolition register today?

It reads only cached files under data/cache/ (see phase01_fetch.py) and
writes data/phase01_metrics.json. No network access, no live City calls.

Run:
    python3 scripts/phase01_fetch.py
    python3 scripts/phase01_detection.py
"""

from __future__ import annotations

import collections
import csv
import datetime
import json
import pathlib
import re
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from demolition_watch.addresses import development_key, parse_addresses  # noqa: E402

CACHE = pathlib.Path(__file__).resolve().parent.parent / "data" / "cache"
OUTPUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "phase01_metrics.json"

# A high-recall proxy for "this application proposes homes".
# Deliberately broad: it is a review-queue filter, not a classifier.
RESIDENTIAL = re.compile(
    r"residen|dwelling|apartment|rental|housing|units|storey|storeys", re.I
)

# Words that suggest the proposal replaces an existing rental building.
RENTAL_LANGUAGE = re.compile(
    r"rental|tenant|rent-controlled|rent controlled|rental replacement|"
    r"replacement rental|purpose-built rental|rgi|social housing",
    re.I,
)

# Words that suggest demolition / replacement of what is there.
REDEVELOPMENT_LANGUAGE = re.compile(
    r"demoli|redevelop|replacement|convert|remove existing|reconstruct", re.I
)


def load(name: str) -> list[dict]:
    with (CACHE / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def as_date(value: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def as_int(value: str | None) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def build_indexes(development, rentsafe, permits, subsidized):
    development_by_key = collections.defaultdict(list)
    for row in development:
        key = development_key(row["STREET_NUM"], row["STREET_NAME"])
        if key:
            development_by_key[key].append(row)

    rentsafe_keys = set()
    for row in rentsafe:
        rentsafe_keys |= parse_addresses(row["SITE_ADDRESS"])

    permit_keys = set()
    for row in permits:
        key = development_key(row["STREET_NUM"], row["STREET_NAME"])
        if key:
            permit_keys.add(key)

    subsidized_keys = set()
    for row in subsidized:
        subsidized_keys |= parse_addresses(
            f"{row['Building Street Number']} {row['Building Address']}"
        )

    return development_by_key, rentsafe_keys, permit_keys, subsidized_keys


def case_keys(case):
    return parse_addresses(case["IBMS Address"]) | parse_addresses(
        case["Address of Existing Rental Building"]
    )


def signals_for(case, index, rentsafe_keys, permit_keys, subsidized_keys, aic_keys):
    keys = case_keys(case)
    rows = [row for key in keys for row in index.get(key, [])]
    approval = as_date(case["City Council Approval Date"])
    prior = [
        row
        for row in rows
        if as_date(row["DATE_SUBMITTED"])
        and approval
        and as_date(row["DATE_SUBMITTED"]) <= approval
    ]
    rezoning = [row for row in prior if row["APPLICATION_TYPE"] == "OZ"]
    text = " ".join((row["DESCRIPTION"] or "") for row in rows)
    has_rental_language = bool(RENTAL_LANGUAGE.search(text))
    has_redevelopment_language = bool(REDEVELOPMENT_LANGUAGE.search(text))
    existing_building = any(
        key in rentsafe_keys or key in permit_keys or key in subsidized_keys for key in keys
    )
    return {
        "any_application": bool(rows) or any(key in aic_keys for key in keys),
        "prior_application": bool(prior),
        "rentsafe": any(key in rentsafe_keys for key in keys),
        "permit": any(key in permit_keys for key in keys),
        "subsidized": any(key in subsidized_keys for key in keys),
        "rezoning": bool(rezoning),
        "residential_rezoning": any(
            RESIDENTIAL.search(row["DESCRIPTION"] or "") for row in rezoning
        ),
        "rental_language": has_rental_language,
        "redevelopment_language": has_redevelopment_language,
        "rental_and_redevelopment": has_rental_language and has_redevelopment_language,
        "rental_evidence": existing_building
        or (has_rental_language and has_redevelopment_language),
        "first_rezoning_days": min(
            (
                (approval - as_date(row["DATE_SUBMITTED"])).days
                for row in rezoning
                if as_date(row["DATE_SUBMITTED"])
            ),
            default=None,
        ),
    }


STRATEGIES = [
    ("RentSafeTO registration only", lambda s: s["rentsafe"]),
    ("Multi-unit building permit only", lambda s: s["permit"]),
    ("RentSafeTO or permit", lambda s: s["rentsafe"] or s["permit"]),
    (
        "Rental evidence (existing building or rental+redevelopment text)",
        lambda s: s["rental_evidence"],
    ),
    ("Any prior application at the address", lambda s: s["prior_application"]),
    ("Any rezoning application", lambda s: s["rezoning"]),
    ("Any residential rezoning application", lambda s: s["residential_rezoning"]),
]


def strategy_recall(cases, signals):
    results = []
    small = [case for case in cases if 0 < as_int(case["Total Rental Homes for Demolition"]) < 10]
    for label, predicate in STRATEGIES:
        hit = sum(1 for case in cases if predicate(signals[case["_id"]]))
        small_hit = sum(1 for case in small if predicate(signals[case["_id"]]))
        results.append(
            {
                "strategy": label,
                "recall": hit,
                "n": len(cases),
                "small_recall": small_hit,
                "small_n": len(small),
            }
        )
    return results


def candidate_volume(development, rentsafe_keys, permit_keys, subsidized_keys):
    per_year = collections.defaultdict(
        lambda: {
            "all": set(),
            "rezoning": set(),
            "residential_rezoning": set(),
            "rental_evidence": set(),
        }
    )
    for row in development:
        year = (row["DATE_SUBMITTED"] or "")[:4]
        if not year.isdigit():
            continue
        folder = row["FOLDERRSN"]
        per_year[year]["all"].add(folder)
        if row["APPLICATION_TYPE"] != "OZ":
            continue
        per_year[year]["rezoning"].add(folder)
        text = row["DESCRIPTION"] or ""
        key = development_key(row["STREET_NUM"], row["STREET_NAME"])
        existing = key is not None and (
            key in rentsafe_keys or key in permit_keys or key in subsidized_keys
        )
        if RESIDENTIAL.search(text):
            per_year[year]["residential_rezoning"].add(folder)
        if existing or (RENTAL_LANGUAGE.search(text) and REDEVELOPMENT_LANGUAGE.search(text)):
            per_year[year]["rental_evidence"].add(folder)
    return [
        {
            "year": year,
            "all_folders": len(values["all"]),
            "rezoning_folders": len(values["rezoning"]),
            "residential_rezoning_folders": len(values["residential_rezoning"]),
            "rental_evidence_folders": len(values["rental_evidence"]),
        }
        for year, values in sorted(per_year.items())
        if int(year) >= 2019
    ]


def precision_proxy(cases, index):
    """Known positives per candidate folder, by submission year.

    This is a lower bound on precision: the register only contains 6+ unit
    projects approved after 2017, and recent applications have not been
    decided yet, so true positives are undercounted for 2024-2026.
    """
    positives = collections.defaultdict(set)
    for case in cases:
        rows = applications_for(case, index)
        approval = as_date(case["City Council Approval Date"])
        rezoning = [
            row
            for row in rows
            if row["APPLICATION_TYPE"] == "OZ"
            and as_date(row["DATE_SUBMITTED"])
            and approval
            and as_date(row["DATE_SUBMITTED"]) <= approval
        ]
        if rezoning:
            first = min(rezoning, key=lambda row: as_date(row["DATE_SUBMITTED"]))
            positives[(first["DATE_SUBMITTED"] or "")[:4]].add(first["FOLDERRSN"])
    return {year: sorted(folders) for year, folders in sorted(positives.items())}


def applications_for(case, index):
    return [row for key in case_keys(case) for row in index.get(key, [])]


def staff_report_links(cases):
    """How the register points at the supporting staff report."""
    direct = agenda = missing = 0
    committees = collections.Counter()
    for case in cases:
        url = (case.get("Link to Staff Report") or "").strip()
        if "legdocs" in url:
            direct += 1
            match = re.search(r"/mmis/\d{4}/([a-z]+)/", url)
            if match:
                committees[match.group(1)] += 1
        elif "secure.toronto.ca" in url:
            agenda += 1
        else:
            missing += 1
    return {
        "direct_pdf_links": direct,
        "agenda_page_links": agenda,
        "missing": missing,
        "committees_with_direct_links": dict(committees),
        "note": "robots.txt disallows bgrd/ for dg, ex, sv, sx, sy, sz; te and ny are allowed and their direct PDFs return HTTP 200",
    }


def register_summary(cases):
    fields = {
        "demolished": "Total Rental Homes for Demolition",
        "demolished_affordable": "Affordable Rental Homes for Demolition",
        "demolished_mid_range": "Mid-Range Rental Homes for Demolition",
        "demolished_high_end": "High-End Rental Homes for Demolition",
        "replaced": "Total Rental Homes Replaced",
        "replaced_affordable": "Affordable Rental Homes Replaced",
        "replaced_mid_range": "Mid-Range Rental Homes Replaced",
        "replaced_high_end": "High-End Rental Homes Replaced",
    }
    totals = {name: sum(as_int(case[field]) for case in cases) for name, field in fields.items()}
    by_year = collections.defaultdict(lambda: {"projects": 0, "demolished": 0, "replaced": 0})
    for case in cases:
        year = case["City Council Approval Date"][:4]
        by_year[year]["projects"] += 1
        by_year[year]["demolished"] += as_int(case[fields["demolished"]])
        by_year[year]["replaced"] += as_int(case[fields["replaced"]])
    by_ward = collections.defaultdict(int)
    for case in cases:
        by_ward[case["(Post 2018) Ward"]] += as_int(case[fields["demolished"]])
    return {
        "projects": len(cases),
        "totals": totals,
        "by_year": dict(sorted(by_year.items())),
        "top_wards_by_units_demolished": sorted(by_ward.items(), key=lambda item: -item[1])[:8],
    }


def main():
    rental_cases = load("rental_demolition.csv")
    development = load("development_applications.csv")
    rentsafe = load("rentsafe_registration.csv")
    permits = load("permits_multiunit.csv")
    subsidized = load("subsidized_housing.csv")
    aic = load("aic_layer.csv")

    index, rentsafe_keys, permit_keys, subsidized_keys = build_indexes(
        development, rentsafe, permits, subsidized
    )
    aic_keys = set()
    for row in aic:
        aic_keys |= parse_addresses(row["FULL_ADDRESS"])

    signals = {
        case["_id"]: signals_for(
            case, index, rentsafe_keys, permit_keys, subsidized_keys, aic_keys
        )
        for case in rental_cases
    }

    recall = strategy_recall(rental_cases, signals)
    holdout = [case for case in rental_cases if case["City Council Approval Date"][:4] >= "2024"]
    holdout_recall = strategy_recall(holdout, signals)
    volume = candidate_volume(development, rentsafe_keys, permit_keys, subsidized_keys)
    positives = precision_proxy(rental_cases, index)

    delays = [
        value["first_rezoning_days"]
        for value in signals.values()
        if value["first_rezoning_days"] is not None and value["first_rezoning_days"] >= 0
    ]
    delay_summary = {
        "n": len(delays),
        "median_days": statistics.median(delays),
        "p25_days": statistics.quantiles(delays, n=4)[0],
        "p75_days": statistics.quantiles(delays, n=4)[2],
    }

    latest = max((int(float(row["SUBMIT_DATE"])) for row in aic if row["SUBMIT_DATE"]), default=0)
    aic_summary = {
        "rows": len(aic),
        "unique_folders": len({row["FOLDERRSN"] for row in aic}),
        "latest_submission": datetime.datetime.fromtimestamp(latest / 1000).date().isoformat()
        if latest
        else None,
        "folders_with_description": len(
            {row["FOLDERRSN"] for row in aic if row["FOLDERDESCRIPTION"]}
        ),
        "folders_with_multiple_properties": sum(
            1 for count in collections.Counter(row["FOLDERRSN"] for row in aic).values() if count > 1
        ),
    }

    unmatched = [
        case["IBMS Address"].strip()
        for case in rental_cases
        if not signals[case["_id"]]["any_application"]
    ]

    metrics = {
        "generated": datetime.date.today().isoformat(),
        "rental_demolition_register": register_summary(rental_cases),
        "staff_report_links": staff_report_links(rental_cases),
        "level1_address_coverage": {
            "with_any_application": sum(1 for s in signals.values() if s["any_application"]),
            "with_prior_application": sum(1 for s in signals.values() if s["prior_application"]),
            "total": len(rental_cases),
            "unmatched": unmatched,
        },
        "strategy_recall": recall,
        "holdout_2024_2026": holdout_recall,
        "volume_by_year": volume,
        "precision_proxy": {
            "note": "known positives per candidate folder; lower bound because the register is incomplete and recent applications are undecided",
            "candidate_counts": volume,
            "known_positive_folders_by_submission_year": {
                year: len(folders) for year, folders in positives.items()
            },
        },
        "first_rezoning_to_approval_days": delay_summary,
        "aic_layer": aic_summary,
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(metrics, indent=2) + "\n")

    print("## Level 1 address coverage")
    print(json.dumps(metrics["level1_address_coverage"], indent=2))
    print("\n## Strategy recall (174 approved cases since 2017)")
    for row in recall:
        print(
            f"  {row['strategy']:58s} {row['recall']:3d}/{row['n']} "
            f"({row['recall'] / row['n']:5.1%})   <10 units: "
            f"{row['small_recall']}/{row['small_n']} ({row['small_recall'] / row['small_n']:.0%})"
        )
    print("\n## Temporal holdout (approved 2024-2026, n=%d)" % len(holdout))
    for row in holdout_recall:
        print(
            f"  {row['strategy']:58s} {row['recall']:3d}/{row['n']} "
            f"({row['recall'] / row['n']:5.1%})"
        )
    print("\n## Candidate volume per year (unique application folders)")
    for row in volume:
        print(
            f"  {row['year']}  all={row['all_folders']:5d}  "
            f"rezoning={row['rezoning_folders']:4d}  "
            f"residential={row['residential_rezoning_folders']:4d}  "
            f"rental_evidence={row['rental_evidence_folders']:4d}"
        )
    print("\n## First rezoning to Council approval")
    print(delay_summary)
    print("\n## Rental demolition register")
    print(json.dumps(metrics["rental_demolition_register"], indent=2))
    print("\n## Live AIC layer")
    print(json.dumps(aic_summary, indent=2))
    print(f"\nwrote {OUTPUT}")


if __name__ == "__main__":
    main()
