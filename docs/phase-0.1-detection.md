# Phase 0.1 — Detection strategy, recall and evidence levels

- **Status:** Complete
- **Date:** 2026-12-04
- **Builds on:** [Phase 0 feasibility](phase-0-feasibility.md)
- **Decision record:** [0002 — Detection strategy and evidence levels](decisions/0002-detection-strategy-and-evidence-levels.md)
- **Reproduce:** `python3 scripts/phase01_fetch.py && python3 scripts/phase01_detection.py`

Phase 0 concluded that detection was feasible but that rental status could not
be read from structured data. This follow-up tests that conclusion against the
174 approved rental-demolition projects the City publishes, compares seven
detection strategies, and estimates the review workload each implies.

The short version: **RentSafeTO-only detection is not viable, but a reviewer
does not need documents to find the candidates.** Reviewing every residential
rezoning application recovers about 92% of known cases for roughly 100–230
reviews a year, and text plus existing-building evidence recovers about 92% with
roughly 45–115 reviews a year. Documents are still required to publish unit
counts, but not to decide what to look at.

---

## 1. Method

### Ground truth

The City's
[Demolition and Replacement of Rental Housing Units](https://open.toronto.ca/dataset/demolition-and-replacement-of-rental-housing-units/)
dataset lists 174 projects approved by Council since 2017 that demolish or
convert six or more rental units. It records the approval date, the number of
rental homes demolished and replaced, and the affordability band of each. This
is the only public, address-level, evidence-backed list of rental demolitions in
the city, so it is the benchmark.

### Candidate sources

| Source | What it contributes | Refresh |
| --- | --- | --- |
| AIC ArcGIS layer | Every application, address, type, status, submission date, description | Same day |
| Development Applications CSV | Historical backfill from 2008, application type and description | ~27 days behind |
| Apartment Building Registration (RentSafeTO) | Registered rental buildings, 3+ storeys and 10+ units | Monthly |
| Building Permits (active + cleared) | Addresses with apartment / multiple-unit permits since 2017 | Daily |
| Subsidized Housing Listings | Social and affordable housing buildings | Annually |
| Rental demolition register | Approved projects, unit counts, affordability | Quarterly |

### Matching

Each benchmark case is matched to applications by normalised address
(`scripts/addresses.py`), using both the IBMS anchor address and the full
"Address of Existing Rental Building" string. Matching handles comma lists,
numeric ranges, multi-word street names and "and"-separated addresses.

Address matching is approximate, so results are reported with a range where it
matters. The stricter matcher uses only the numbers actually written in the
address; the looser one expands numeric ranges such as `65-99` to every
intermediate number. The gap between them is small (see §3.1).

### Signals

- **RentSafeTO** — the address is a currently registered rental building.
- **Permit** — the address has an apartment or multiple-unit building permit.
- **Subsidized** — the address is in the subsidized housing listings.
- **Rental language** — the application description mentions rental, tenants,
  replacement rental units, purpose-built rental, RGI or social housing.
- **Redevelopment language** — the description mentions demolition,
  redevelopment, replacement, conversion or reconstruction.
- **Residential rezoning** — an `OZ` (official plan / zoning) application whose
  description mentions homes, units, storeys, apartment or residential.

### Temporal holdout

To reduce overfitting, the rules are reported on all 174 cases and separately on
the 69 cases approved in 2024–2026, which were not used to choose the keyword
sets.

---

## 2. The benchmark is not the whole market

The register only contains projects that were **approved** and that involve
**six or more units**. It excludes refused applications, applications still in
process, conversions below six units and anything Council approved before 2017.
Recall measured against it is therefore recall on a biased, lagged sample. It is
the best available benchmark, not a complete label set.

---

## 3. Findings

### 3.1 RentSafeTO-only detection misses most of the problem

| Strategy | Recall (174) | Recall, <10 units (45) | Recall, 2024–26 holdout (69) |
| --- | ---: | ---: | ---: |
| RentSafeTO registration only | 39% | 13% | 41% |
| Multi-unit building permit only | 78% | 71% | 65% |
| RentSafeTO **or** permit | 82% | 71% | 70% |
| Rental evidence (building or text) | 92% | 91% | 87% |
| Any prior application at the address | 97% | 93% | 99% |
| Any rezoning application | 93% | 87% | 97% |
| Any residential rezoning application | 92% | 87% | 94% |

A stricter address matcher lowers the figures by a few points (RentSafeTO 35%,
permit 70%, rental evidence 88%, residential rezoning 93%) but does not change
the ranking. The RentSafeTO-only strategy is the weakest by a wide margin,
because the programme only covers buildings with 3+ storeys and 10+ units.

This confirms the main critique of Phase 0: filtering to the rental registry
would have missed 39 of the 45 known cases below ten units.

### 3.2 Structured building data is strong; text adds the small buildings

Of the 174 known cases:

| Evidence available | Cases |
| --- | ---: |
| Existing-building evidence **and** rental/redevelopment text | 89 |
| Existing-building evidence only | 53 |
| Rental/redevelopment text only | 18 |
| Neither | 14 |

Text is not a substitute for building data, but it is not redundant either: it
adds 18 cases that no registry or permit record catches, and 9 of those are
buildings below ten units. This is the group RentSafeTO was never going to see.

The Phase 0 "7% mention rental and demolition" figure was measured with a very
narrow keyword pair on the live layer. A broader language set
(rental/replacement/redevelopment), checked on a 2024–2026 holdout, performs
much better and is not simply memorising the benchmark.

### 3.3 The best review queue is "every residential rezoning"

If the goal is high recall with a bounded human cost, the simplest defensible
rule is:

> Queue every `OZ` application whose description proposes homes, and rank it by
> rental evidence.

That recovers 92% of known cases. At roughly 100–230 applications a year, a
two-minute triage is 3–8 hours of work annually. The rental-evidence filter cuts
the queue to about 45–115 a year at 88–92% recall, but it is less transparent
and depends on keyword tuning.

The practical design is both: **auto-flag** the high-confidence subset (Level 2)
and **queue** the rest of the residential rezonings for a quick look. That keeps
recall near the union of the two, without asking a reviewer to read every
application in the city.

### 3.4 Candidate volume

Unique application folders per year:

| Year | All applications | Rezonings | Residential rezonings | Rental evidence |
| --- | ---: | ---: | ---: | ---: |
| 2019 | 450 | 152 | 132 | 72 |
| 2020 | 451 | 164 | 146 | 74 |
| 2021 | 843 | 238 | 222 | 115 |
| 2022 | 691 | 244 | 229 | 109 |
| 2023 | 357 | 118 | 102 | 43 |
| 2024 | 363 | 166 | 143 | 78 |
| 2025 | 390 | 192 | 167 | 71 |
| 2026* | 296 | 115 | 90 | 42 |

\* 2026 is partial (to 5 November in the CSV, 2 December in the live layer).

Annual review workload at 2, 5 and 10 minutes per candidate:

| Queue | Candidates/yr | 2 min | 5 min | 10 min |
| --- | ---: | ---: | ---: | ---: |
| Rental evidence | ~45–115 | 1.5–4 h | 4–10 h | 8–19 h |
| Residential rezoning | ~100–230 | 3–8 h | 8–19 h | 17–38 h |
| All rezonings | ~120–245 | 4–8 h | 10–20 h | 20–41 h |
| All applications | ~360–840 | 12–28 h | 30–70 h | 60–140 h |

Even the widest queue is feasible for one person at a two-minute triage; at ten
minutes it becomes a part-time job. The constraint is not capacity, it is
keeping the queue honest.

### 3.5 The warning window is long

For the 162 known cases with a rezoning application before approval:

- median time from first rezoning submission to Council approval: **796 days**
- 25th percentile: 475 days
- 75th percentile: 1,127 days

An application-level alert therefore arrives years before the approved-only
dataset, and usually well before a demolition permit. This is the product's
core value, and it does not depend on documents.

### 3.6 The live layer carries descriptions

The AIC ArcGIS layer is not just an index:

- 15,486 rows covering 7,417 folders
- 7,041 folders have a description
- 2,173 folders cover more than one property
- latest submission observed: **2026-12-02**, versus 2026-11-05 in the CSV

That means text classification and multi-address matching can run at one-day
latency, without waiting for the monthly CSV. The CSV remains the historical
backfill.

### 3.7 Document access: better than Phase 0 concluded

Phase 0 concluded that all planning background documents were disallowed and
that documents were effectively unavailable. The wider check found that only
six committee codes are disallowed. `robots.txt` blocks
`/legdocs/mmis/*/bgrd/` for `dg`, `ex`, `sv`, `sx`, `sy` and `sz`; the planning
and community council codes `te` and `ny` are **allowed**.

The register currently links 10 records directly to a staff-report PDF (all
`te` or `ny`, all 2026). All ten returned HTTP 200 and a valid PDF. They contain
the authoritative numbers: the 164 Isabella report states 38 existing rental
units to demolish, 50 replacement units, the linked `RH` and `OZ` file numbers,
and the Tenant Assistance Plan.

The other 164 records link to `secure.toronto.ca/council/agenda-item.do`, which
returns HTTP 403 to non-browser clients. Those PDFs are not reachable from the
link alone.

| Source | Status | Stage | Useful for |
| --- | --- | --- | --- |
| AIC attachments (`api.toronto.ca/aic/...`) | reCAPTCHA token required | application | Housing Issues Report, Planning Rationale |
| Committee staff report, direct PDF (`te`, `ny`) | robots-allowed, HTTP 200 | committee decision | unit counts, replacement, RH/OZ linkage |
| Committee staff report, agenda page | HTTP 403 | committee decision | manual only |
| `bgrd` for `dg`, `ex`, `sv`, `sx`, `sy`, `sz` | robots-disallowed | — | do not fetch |
| OLT decisions (via CanLII) | HTTP 403 | appeal | manual only |
| Developer-hosted documents | public, inconsistent | application | supplementary evidence |
| Rental demolition register | open, OGL-Toronto | approval | approved unit counts and affordability |

This is not binary: **early documents are gated, late documents are open.** A
staff report appears at the committee decision stage, roughly two years after
the application, so it does not restore early-warning evidence. It does mean
that:

- unit counts for committee-stage and approved projects can be collected
  automatically, within robots.txt, where the link is direct;
- the register's numbers can be validated against the source report;
- the manual workflow is still required for AIC attachments at application
  time.

The City data request in [city-data-request.md](city-data-request.md) should
still be sent, because it would unblock application-stage documents. The
project does not depend on a reply.

---

## 4. Precision, false positives and what is not measured

Recall is measured; precision is not, at least not cleanly.

- The benchmark contains only approved 6+ unit projects. A flagged application
  that is refused, withdrawn, below six units or still in process looks like a
  false positive even when the underlying signal is correct.
- Recent applications have not been decided, so the 2024–2026 cohorts are
  under-labelled. The known-positive rate per rezoning in 2025 is 4%, but that
  number will rise as those applications are decided.
- A rough lower bound on precision for the rezoning queue is 5–12% in
  completed years. That sounds low, but the queue is a triage list, not a
  published claim; the cost of a false positive is two minutes.

What is **not** measured and should not be claimed:

- whether the alerts reach tenants before a landlord's formal notice;
- how many rental demolitions never appear in the register (refused, small,
  pre-2017, converted without approval);
- the accuracy of the keyword rules on languages other than English or on
  unusually terse descriptions;
- whether a flagged address is actually tenanted at the time of the application.

These are prospective questions. The first can be studied by recording, for
each alert, the date it was published and asking tenants when they were
notified. The second needs a manual audit of refused and small applications.

---

## 5. Three evidence levels

The product should publish three distinct states, never blurred:

### Level 1 — Application detected

> A development application has been filed at this address.

- Source: AIC record.
- Published automatically.
- **No claim** about demolition, tenure or displacement.
- Includes application type, status, submission date, planner contact and a
  link to the City's page.

### Level 2 — Possible rental displacement

> An application proposes redevelopment at an address that appears to contain
> rental housing. This is not a decision and not a notice.

- Source: Level 1 plus at least one of:
  - the address is a registered rental building (RentSafeTO, subsidized);
  - the address has a multi-unit building permit;
  - the application description uses rental and redevelopment language.
- Published automatically, clearly labelled **possible** and **unverified**.
- Unit counts stay null.
- The page explains why the address was flagged, so a reader can judge it.

### Level 3 — Documented demolition proposal

> A source document confirms that rental housing is proposed for demolition.

- Source: a Housing Issues Report, Planning Rationale or staff report,
  retrieved and reviewed by a person.
- Published only after review, with:
  - source URL, retrieval timestamp, document title and version;
  - existing rental units, units to be demolished, replacement units;
  - affordability band where stated;
  - reviewer and review date.
- Still **not** an approval, an eviction notice or an obligation to leave.

The approved rental-demolition register supplies Level 3 for 174 historical
projects immediately. New applications reach Level 3 only through the manual
document workflow.

---

## 6. What can be published from the register now

The register is enough for a substantial launch dataset, independent of any
alert subscriber.

**174 approved projects since 2017**

| Measure | Units |
| --- | ---: |
| Rental homes approved for demolition | 7,145 |
| — affordable | 4,343 (61%) |
| — mid-range | 2,303 (32%) |
| — high-end | 433 (6%) |
| Rental homes approved for replacement | 7,254 |
| — affordable | 4,583 (63%) |
| — mid-range | 2,263 (31%) |
| — high-end | 408 (6%) |

By approval year:

| Year | Projects | Demolished | Replaced |
| --- | ---: | ---: | ---: |
| 2017 | 11 | 320 | 304 |
| 2018 | 6 | 332 | 338 |
| 2019 | 19 | 826 | 816 |
| 2020 | 12 | 224 | 203 |
| 2021 | 9 | 352 | 365 |
| 2022 | 23 | 867 | 853 |
| 2023 | 25 | 1,680 | 1,791 |
| 2024 | 28 | 1,163 | 1,136 |
| 2025 | 18 | 319 | 317 |
| 2026* | 23 | 1,062 | 1,131 |

\* 2026 is partial.

Wards with the most rental units approved for demolition: 13 (1,628),
12 (1,095), 11 (548), 15 (518), 18 (450), 8 (404), 16 (391), 4 (338).

Caveats that must travel with these numbers:

- These are **approvals**, not completed demolitions.
- The register counts only projects of six or more units.
- Replacement units are commitments at approval; delivery is not tracked here.
- The City's affordability definitions are bands, not rents; do not relabel
  them as "affordable housing" without quoting the definition.
- Some projects replace more units than they demolish; the citywide totals hide
  that variation.

Publishable angles: rental losses by year and ward; the affordable share of
what is demolished and replaced; the gap between approval and demolition
permit; the concentration of losses in a few wards; and the long approval
timeline.

---

## 7. Updated implementation plan

### Phase 1 — Ingest and diff (week 1)

- Poll the AIC ArcGIS layer daily; store an immutable JSON snapshot.
- Diff against the previous snapshot: new folders, status changes, date changes.
- Backfill history from the Development Applications CSV.
- Normalise addresses and attach RentSafeTO, permit, subsidized and affordable
  housing references.
- Record first-seen timestamps for every folder.

**Done when:** a new application appears in the local store within 24 hours of
appearing in the AIC layer, with a first-seen timestamp.

### Phase 2 — Candidate queue and Level 1/2 pages (weeks 2–3)

- Auto-classify every application into Level 1, and flag Level 2 where rental
  evidence exists.
- Rank the review queue: rental evidence first, then residential rezonings.
- Build the reviewer view: address, application, signals, evidence links.
- Publish address pages at Level 1 and Level 2 with explicit disclaimers.
- Search, map, and ward/neighbourhood filters.

**Done when:** a reviewer can triage a candidate in under two minutes and the
public page never implies approval or eviction.

### Phase 3 — Level 3 document workflow (weeks 4–5)

- Reviewer opens the City page, downloads the relevant report, uploads it.
- Extraction proposes unit counts and affordability; the reviewer confirms.
- Store document URL, retrieval time, title, version and reviewer.
- Publish Level 3 only after confirmation.

**Done when:** at least ten historical cases have been taken from Level 2 to
Level 3 with full provenance, and the extraction agrees with the City register.

### Phase 4 — Alerts, exports and research (week 6)

- Address-level email alerts, double opt-in, unsubscribe.
- Explain what an alert does and does not mean.
- Public JSON/CSV export of the approved-demolition dataset with attribution.
- First research piece from §6.
- Measure first-seen-to-publication latency and alert delivery.

---

## 8. Decisions this implies

1. **Do not** restrict detection to RentSafeTO.
2. **Do** treat every residential rezoning as a review candidate.
3. **Do** auto-flag Level 2 on rental evidence, but label it unverified.
4. **Do not** publish unit counts without a reviewed document.
5. **Do** keep the approved register as the Level 3 historical backbone.
6. **Do not** write scrapers for reCAPTCHA, Council pages or `legdocs`.
7. **Do** keep the City data request open, but do not block on it.

---

## 9. Reproducibility and limits of this study

- All inputs are cached under `data/cache/` by `scripts/phase01_fetch.py`; the
  analysis is offline and deterministic given the cache.
- `scripts/test_addresses.py` covers the address parser.
- The keyword sets were chosen after inspecting a sample of descriptions, then
  checked on a 2024–2026 holdout. That reduces, but does not eliminate,
  overfitting risk.
- The ground truth is the City's own approved list, not an independent audit.
- No second reviewer has checked the matches. Treat the figures as a strong
  indication, not a peer-reviewed measurement.
