# 0001 — Data access constraints and MVP shape

- **Status:** Accepted
- **Date:** 2026-12-04
- **Supersedes:** none
- **Related:** [Phase 0 findings](../phase-0-feasibility.md)

## Context

Phase 0 established four facts:

1. The AIC ArcGIS layer is a public, fresh, daily-updated source of application
   records, including address, coordinates, status and submission date.
2. Rental demolition is not a distinct application type, and structured
   descriptions mention both "rental" and "demolition" in only about 7% of
   known cases.
3. Rental unit counts are published only after Council approval, quarterly,
   for 6+ unit projects.
4. Application documents sit behind a reCAPTCHA-gated API, Council pages block
   non-browser clients, and `robots.txt` disallows the planning background
   directories.

The original specification assumed automated document download, OCR and LLM
extraction at application time. That assumption does not hold against the
current public access controls.

## Decision

Build the MVP around what is openly and lawfully automatable, and treat
document-derived facts as a reviewed layer rather than an automated one.

Specifically:

- **Detection** uses the AIC ArcGIS layer, polled daily, with versioned
  snapshots of every field that can change.
- **Rental reference** uses the RentSafeTO Apartment Building Registration
  dataset.
- **History and approved unit counts** use the Demolition and Replacement of
  Rental Housing Units dataset, labelled as approved.
- **Candidate classification** combines address matching with a human review
  of the AIC page. A reviewer records the evidence URL, retrieval date,
  reviewer identity and confidence.
- **No automated fetching** of AIC attachments, `secure.toronto.ca` Council
  pages, or `legdocs` PDFs.
- **No unit counts at application time** unless a document has been reviewed.
  The UI shows "not yet documented" rather than an inferred number.
- **No claims about tenant notification timing** until measured.

## Alternatives considered

### A. Scrape documents with a headless browser and solve reCAPTCHA

Rejected. It defeats an explicit anti-bot control, risks blocking and
reputational damage, and is fragile. A public-interest project should not build
on circumvention.

### B. Use only the approved rental demolition dataset

Rejected as the core. It is accurate but backward-looking by a median of 807
days. It would make the product a history site, not an early-warning system.

### C. Wait for City data access before building

Rejected. Detection, mapping, search, subscriptions and history can all ship
without documents. Waiting delays public value and leaves no lever for
negotiating access.

### D. Build the full specified pipeline and accept degraded extraction

Rejected. It would produce confident-looking numbers without evidence, which is
the exact failure mode the specification warns against.

## Consequences

**Positive**

- The MVP is buildable now with no credentials and near-zero infrastructure
  cost.
- Every published claim is traceable.
- The product stays inside the City's access terms.

**Negative**

- Coverage of confirmed rental demolitions will be incomplete at launch.
- A human review queue is required, roughly one candidate property per week
  based on the trailing-year match rate.
- Some users will see "possible" where they want a number.
- Unit counts and document evidence will lag the application.

**Follow-up**

- Open a written request with City Planning and Open Data for API or bulk
  access to attachments and RH file linkage.
- Start a daily first-seen snapshot on day one so publication latency becomes
  a measured number, not a claim.
- Revisit this decision if access is granted.
