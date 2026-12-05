# Working agreements

Demolition Watch is a public-interest data project. Correctness, provenance and
not causing harm matter more than shipping fast.

## Status

Phase 0 and Phase 0.1 are complete. Read
`docs/phase-0.1-detection.md` and `docs/decisions/0002-detection-strategy-and-evidence-levels.md`
before proposing implementation work. Do not build automated document scraping:
see `docs/decisions/0001-data-access-and-mvp-shape.md`.

Milestones 1–7 are implemented in `demolition_watch/`: ingestion, change
detection, detection engine, public site, review interface, notifications and
printable notices. The first public static release is deployed; the optional
VPS deployment remains prepared locally. Check docs/free-deployment.md for the
hosted publication status and its current limitations.
Do not write more research or planning documents unless a finding changes a
decision.

The public release is a free static export on Cloudflare, refreshed by a
scheduled GitHub Action from a separate Neon Free database. See
docs/free-deployment.md. Manual review is implemented and runs locally against
the same database; it is not part of the static site and needs no public admin
surface. Email subscriptions stay off. Never upgrade a plan or purchase a VPS
to complete the first release. Publish automatic flags with their unverified
labels; preserve the evidence rules below.

## Commands

```bash
docker compose up -d
.venv/bin/python -m demolition_watch db init
.venv/bin/python -m demolition_watch ingest [--refresh] [--only SOURCE]
.venv/bin/python -m demolition_watch stats
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m compileall -q demolition_watch scripts tests

# Phase 0 probes and the Phase 0.1 analysis
python3 scripts/verify_sources.py [--deep]
python3 scripts/phase01_fetch.py
python3 scripts/phase01_detection.py
```

Use the Python standard library until a dependency has been agreed. The one
agreed production dependency is `psycopg` (PostgreSQL driver). Ask before
adding another.

## Rules

- **Never bypass an access control.** The AIC document API is reCAPTCHA-gated
  by design. Council agenda pages block non-browser clients. `robots.txt`
  disallows `legdocs` `bgrd` paths for committees `dg`, `ex`, `sv`, `sx`, `sy`
  and `sz`; it allows `te`, `ny` and the other planning/community council
  codes. CanLII/OLT decisions block non-browser clients. Do not write a scraper
  for a gated or disallowed source. A person may open the public page and
  upload the document; direct `te`/`ny` staff-report PDFs may be fetched within
  `robots.txt`.
- **No inference without evidence.** Unknown values stay null. If a rental unit
  count is not documented, the UI says so.
- **Every extracted claim needs provenance**: source URL, retrieval timestamp,
  document version, and the extractor or reviewer.
- **Respect the three evidence levels.** Level 1 (application detected),
  Level 2 (possible rental displacement, unverified) and Level 3 (documented
  demolition proposal). Never publish Level 2 language as if it were Level 3.
- **Language safety.** An application is not an approval, an eviction notice,
  or an obligation to leave. Never imply otherwise in code, copy, or metadata.
- **No personal information** beyond an email address and subscription target.
  Do not publish planner personal contact details beyond what the City already
  publishes.
- **Licensing.** City data is OGL-Toronto; attribution is required. Do not
  redistribute documents whose rights are unclear.
- **Data is not committed.** Raw downloads and database dumps live outside git.
- **Two database roles.** Schema changes run as the owner; ingestion and the
  app run as `demolition_watch_app`, which cannot create or drop objects. Do
  not give the runtime role DDL rights to "make things simpler".
- **Provenance is append-only.** `source_snapshot` and `ingestion_error`
  reject updates and deletes. Add the same guard to any new evidence table
  (`forbid_mutation()` exists for this) rather than editing history.
- **Admin security fails closed.** Missing or invalid credentials, a missing
  origin, or a non-JSON body must be rejected, never defaulted to allowed. See
  `docs/security-baseline.md`.

## Code style

- Python: clear names, type hints on public functions, no abbreviations.
- Standard library only unless agreed.
- Tests must be hermetic; never call live City endpoints in tests. Use fixtures
  captured from the probe.

## Git

- One focused change per PR.
- Commit messages say what changed and why.
- No secrets, no `.env`, no downloaded datasets.
- Do not force-push without explicit approval.
