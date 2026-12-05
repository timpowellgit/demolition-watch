# Working agreements

Demolition Watch is a public-interest data project. Correctness, provenance and
not causing harm matter more than shipping fast.

## Status

Phase 0 is complete. Read `docs/phase-0-feasibility.md` before proposing
implementation work. Do not build automated document scraping: see
`docs/decisions/0001-data-access-and-mvp-shape.md`.

## Commands

There is no application yet. The only runnable code is the verification probe:

```bash
python3 scripts/verify_sources.py
python3 scripts/verify_sources.py --deep
python3 -m compileall scripts
```

Use the Python standard library until a dependency has been agreed. Ask before
adding a production dependency.

## Rules

- **Never bypass an access control.** The AIC document API is reCAPTCHA-gated
  by design. Council pages block non-browser clients. `robots.txt` disallows
  `legdocs` background documents. Do not write a scraper for any of them.
- **No inference without evidence.** Unknown values stay null. If a rental unit
  count is not documented, the UI says so.
- **Every extracted claim needs provenance**: source URL, retrieval timestamp,
  document version, and the extractor or reviewer.
- **Language safety.** An application is not an approval, an eviction notice,
  or an obligation to leave. Never imply otherwise in code, copy, or metadata.
- **No personal information** beyond an email address and subscription target.
  Do not publish planner personal contact details beyond what the City already
  publishes.
- **Licensing.** City data is OGL-Toronto; attribution is required. Do not
  redistribute documents whose rights are unclear.
- **Data is not committed.** Raw downloads and database dumps live outside git.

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
