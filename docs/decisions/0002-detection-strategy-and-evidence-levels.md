# 0002 — Detection strategy and evidence levels

- **Status:** Accepted
- **Date:** 2026-12-04
- **Supersedes:** the detection and classification parts of
  [0001](0001-data-access-and-mvp-shape.md)
- **Related:** [Phase 0.1 findings](../phase-0.1-detection.md)

## Context

Phase 0 recommended building the MVP around RentSafeTO address matches with a
human review queue. That recommendation was tested against the City's 174
approved rental-demolition projects and found to be too narrow:

- RentSafeTO-only detection recovers **39%** of known cases, and only **13%**
  of cases below ten units, because the programme only covers buildings with
  3+ storeys and 10+ units.
- Multi-unit building permits recover 78%, but still miss buildings with no
  permit since 2017.
- Rental and redevelopment language in application descriptions adds 18 cases
  that no building record catches, 9 of them below ten units.
- Reviewing every residential rezoning application recovers 92% of known cases
  for roughly 100–230 reviews a year.

The original specification also assumed automated document extraction at
application time. Phase 0 established that this is not available without City
permission. That constraint still holds.

## Decision

### 1. Detection is multi-signal, not registry-only

A candidate is any application at an address with at least one of:

- a RentSafeTO or subsidized housing match;
- a multi-unit building permit at the address;
- rental language **and** redevelopment language in the description;
- a residential rezoning that the reviewer has not yet triaged.

Signals are stored separately and shown to the reviewer. They are never merged
into a single opaque score that the public sees.

### 2. The review queue is every residential rezoning, ranked

Auto-flagging is not the same as coverage. Every `OZ` application whose
description proposes homes enters the queue, ordered by rental evidence. A
reviewer can dismiss or promote it in about two minutes. This keeps recall near
the union of the signals without pretending the classifier is complete.

### 3. Publish three evidence levels

- **Level 1 — Application detected.** Automatic. No demolition claim.
- **Level 2 — Possible rental displacement.** Automatic, labelled possible and
  unverified. Unit counts null. Reasons for the flag shown.
- **Level 3 — Documented demolition proposal.** Human-reviewed document with
  provenance. Unit counts and affordability only here.

Level 2 must never be worded as a decision, an approval, an eviction notice or
an instruction to leave.

### 4. Documents are retrieved by a person, not a scraper

The reviewer opens the City's public page and downloads the report. The
pipeline extracts and validates; the reviewer confirms. No automated access to
AIC attachments, Council pages or `legdocs` background files.

### 5. The approved register is the historical backbone

The 174 approved projects give Level 3 data from launch and support original
research. They are labelled as approvals, not completed demolitions.

### 6. Ingest the live layer, backfill from the CSV

The AIC ArcGIS layer carries descriptions and multi-property folders at
one-day latency. The Development Applications CSV is the historical backfill.
Both are stored with first-seen timestamps.

## Alternatives considered

### A. Keep RentSafeTO-only detection

Rejected. It would miss most of the problem, especially smaller rental
buildings, and would make the product's coverage claim misleading.

### B. Use a single machine-learning classifier

Deferred. There is no labelled training set beyond 174 approved cases, the
negatives are unlabelled, and a learned score would be harder to explain to a
reviewer or a tenant. Transparent rules plus a human queue are more defensible
at this scale. Revisit when there are prospective labels.

### C. Publish Level 2 as if it were confirmed

Rejected. It would repeat the failure mode the specification warns about:
confident claims without evidence.

### D. Wait for City document access

Rejected. Detection, Level 1/2 pages, the queue, history and research can ship
now. The access request remains open in parallel.

## Consequences

**Positive**

- Recall rises from about 39% to about 92% without documents.
- The review load stays within one person's capacity.
- Every published claim has a clear evidence level.
- The design is explainable to a reviewer and to a tenant.

**Negative**

- The queue includes many applications that are not rental demolitions.
- Level 2 pages will sometimes be wrong; the labelling and wording must carry
  that.
- Unit counts remain unavailable for new applications until reviewed.
- Keyword rules need maintenance and a periodic audit against refused and small
  applications.

**Follow-up**

- Build the first-seen snapshot in Phase 1 so publication latency is measured.
- Audit a sample of Level 2 flags that never reach Level 3 to estimate false
  positives.
- Revisit a learned classifier once prospective labels exist.
