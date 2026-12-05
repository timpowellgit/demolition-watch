# Demolition Watch

An independent, open-source project to detect Toronto rental properties facing
demolition, redevelopment or tenant displacement — and to tell the people who
live there before it is too late to act.

**First release: free static hosting, automatic flags and City approval data.
Manual document review and email subscriptions are Phase 2.** The application
is live at [demolition-watch.common-record.workers.dev](https://demolition-watch.common-record.workers.dev).
No paid server, domain purchase or mail provider is required.
See [free deployment](docs/free-deployment.md).

The public release includes six City datasets, automatic flags, address search,
maps, property pages, approval statistics and RSS. The local application also
includes an authenticated review workflow that publishes Level 3 only from a
reviewed document, subscriptions with double opt-in, and printable notices.
Those operator features are deferred to Phase 2. See [Running it](#running-it) and
[Deployment](docs/deployment.md).

Start with the two research reports:

- [Phase 0.1 — detection, recall and evidence levels](docs/phase-0.1-detection.md)
  — how well five detection strategies perform against the City's 174 approved
  rental demolitions, what the review workload is, and how to publish claims
  without overstating them.
- [Phase 0 — data feasibility](docs/phase-0-feasibility.md) — what the City
  publishes, how fresh it is, and what cannot be automated.

Supporting material:

- [Data source register](docs/data-sources.md) — verified endpoints, fields,
  refresh cadence, licences and access limits.
- [Security baseline](docs/security-baseline.md) — current controls, what is
  still missing, and the rules for the administrative interface.
- [Deployment](docs/deployment.md) — what the application needs, first
  deployment, daily jobs, backup and restore.
- [Competitive landscape](docs/competitive-landscape.md) — what already exists
  in Toronto and where the real gap is.
- [Decision record 0001](docs/decisions/0001-data-access-and-mvp-shape.md) —
  data access constraints and why the MVP is narrower than the specification.
- [Decision record 0002](docs/decisions/0002-detection-strategy-and-evidence-levels.md)
  — multi-signal detection and the three evidence levels.
- [Draft City data request](docs/city-data-request.md) — the access ask that
  would remove the manual document step.
- [Original project specification](docs/specification.md).

## Headline findings

1. **Application data is open and fresh.** The AIC ArcGIS layer has 15,486 rows
   covering 7,417 application folders, showed a submission from the previous
   day, and carries a description for 7,041 folders. The open-data CSV was 27
   days behind it.
2. **RentSafeTO-only detection is not viable.** Matching the rental registry
   recovers only 39% of the 174 approved rental demolitions, and 13% of cases
   below ten units. The programme only covers buildings with 3+ storeys and
   10+ units.
3. **Multi-signal detection works.** Building permits, rental language and
   redevelopment language together recover about 92% of known cases. Text
   alone adds 18 cases that no building record catches, 9 of them small
   buildings.
4. **The review load is manageable.** Reviewing every residential rezoning
   application recovers about 92% of known cases for roughly 100–230 reviews a
   year — 3–8 hours at two minutes each. The narrower rental-evidence queue is
   45–115 a year.
5. **The warning window is long.** Median time from the first rezoning
   application to Council approval is **796 days** (25th percentile 475, 75th
   percentile 1,127). An application-level alert is years ahead of the
   approved-only dataset.
6. **Documents are gated early and open late.** AIC attachments at application
   time require a reCAPTCHA token, and Council agenda pages return 403. But
   committee staff reports for the planning committees `te`/`ny` are
   robots-allowed and directly downloadable: all 10 direct links in the
   register returned valid PDFs with unit counts. Early warning still needs the
   AIC page or a person; late evidence can be automated.
7. **The approved register supports launch research.** 174 projects since 2017:
   7,145 rental homes approved for demolition, 7,254 approved for replacement,
   61% of demolished units in the affordable band. All from open data, with
   full provenance.
8. **The early-warning claim is still unproven.** Applications appear within
   about a day, long before approval, but nothing public records when a
   landlord notified tenants. That needs a prospective study.

## Running it

Requires Docker and Python 3.12 or newer.

```bash
docker compose up -d                     # PostgreSQL 17 on localhost:55433
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m demolition_watch db init
.venv/bin/python -m demolition_watch ingest
.venv/bin/python -m demolition_watch stats
```

`ingest` reuses a snapshot already downloaded today. Add `--refresh` to pull
again, or `--only aic_applications` to load one source.

The first run on 2026-12-04 imported:

| Table | Rows |
|---|---:|
| `property` | 25,586 |
| `property_address` | 35,596 |
| `application` | 12,286 (7,417 live, 8,639 historical, 3,770 in both) |
| `property_link` | 82,450 |
| `rental_building` | 4,189 (3,611 RentSafeTO, 578 subsidized) |
| `permit` | 49,337 |
| `demolition_approval` | 174 |

Address normalisation works across sources: the 174 approved demolitions join
to at least one development application for 169 of them, which is exactly the
Phase 0.1 figure.

Design notes:

- Every download is stored as a gzipped CSV snapshot with its SHA-256. The
  same content is never stored twice.
- Ingestion is idempotent. Running it twice leaves the row counts unchanged.
- A bad row is recorded in `ingestion_error` and the run continues; a failed
  source is recorded in `ingestion_run` with its traceback.
- Where the live AIC layer and the lagged development-application CSV
  disagree, the live layer wins. `status_source` records which one was used.
- Migrations run as the schema owner; ingestion runs as a least-privilege role
  that cannot create or drop tables. Snapshots and ingestion errors are
  append-only, enforced by trigger. See
  [security baseline](docs/security-baseline.md).

If the database volume already exists from before the role split, recreate it
once with `docker compose down -v && docker compose up -d`. Raw snapshots are
kept outside the volume, so reloading is quick.

## Reproduce the numbers

The probes use only the Python standard library and public endpoints.

Phase 0:

```bash
python3 scripts/verify_sources.py
python3 scripts/verify_sources.py --deep
```

Phase 0.1:

```bash
python3 scripts/phase01_fetch.py        # cache public datasets in data/cache/
python3 scripts/phase01_detection.py    # recall, volume, latency, register stats
```

Downloaded data is git-ignored. Figures drift as the City updates its data; the
reports record the values observed on 2026-12-04.

## Principles

- Evidence over inference: unknown values stay null.
- Every published claim carries an evidence level and a source.
- An application is not an approval, an eviction notice, or an obligation to
  leave. The product must say so plainly, everywhere.
- No personal information beyond what is necessary to operate notifications.
- Open data in, open data out, with attribution.

## Licence

Code licence to be chosen. City data is used under the
[Open Government Licence – Toronto](https://open.toronto.ca/open-data-licence/).
