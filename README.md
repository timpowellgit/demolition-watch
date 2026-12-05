# Demolition Watch

An independent, open-source project to detect Toronto rental properties facing
demolition, redevelopment or tenant displacement — and to tell the people who
live there before it is too late to act.

**Status: Phase 0 (data feasibility) complete. No production code yet.**

The Phase 0 report is the main artefact in this repository:

- [Phase 0 findings](docs/phase-0-feasibility.md) — what the City actually
  publishes, how fresh it is, what cannot be automated, and a conditional
  go/no-go recommendation.
- [Data source register](docs/data-sources.md) — verified endpoints, fields,
  refresh cadence, licences and access limits.
- [Competitive landscape](docs/competitive-landscape.md) — what already exists
  in Toronto and where the real gap is.
- [Decision record 0001](docs/decisions/0001-data-access-and-mvp-shape.md) —
  why the MVP is narrower than the original specification.
- [Draft City data request](docs/city-data-request.md) — the access ask that
  unblocks automated document evidence.
- [Original project specification](docs/specification.md).

## Headline findings

1. **Application data is open and fresh.** The City's Application Information
   Centre is backed by a public ArcGIS layer with 15,486 active records,
   updated the same day, and 1,571 unique applications submitted in the
   trailing 12 months. The open-data CSV is roughly a month behind it.
2. **Rental status is not in the application record.** Only about 7% of known
   rental-demolition applications describe themselves as both "rental" and
   "demolition" in their structured description.
3. **Unit counts only exist after approval.** The City publishes rental
   demolition unit counts quarterly, for approved applications of 6+ units,
   since 2017. The median gap from application submission to Council approval
   in that dataset is **807 days**.
4. **Documents are gated.** The AIC document API requires a reCAPTCHA token;
   Council agenda pages block non-browser clients; `robots.txt` disallows the
   planning background-document directories. Unattended document extraction is
   therefore not available without City permission.
5. **The early-warning claim is plausible but unproven.** Applications appear
   in the AIC layer within about a day of submission, long before approval.
   Whether that precedes landlords' formal notice to tenants cannot be measured
   from public data.

## Reproduce the numbers

The probe uses only the Python standard library and public endpoints:

```bash
python3 scripts/verify_sources.py
python3 scripts/verify_sources.py --deep   # slower address-match analysis
```

It prints the live counts, freshness, and (with `--deep`) the address-match
and classification-recall figures quoted in the Phase 0 report. Figures drift
as the City updates its data; the report records the values observed on
2026-12-04.

## Principles

- Evidence over inference: unknown values stay null.
- Every claim links back to a municipal source.
- An application is not an approval, an eviction notice, or an obligation to
  leave. The product must say so plainly, everywhere.
- No personal information beyond what is necessary to operate notifications.
- Open data in, open data out, with attribution.

## Licence

Code licence to be chosen. City data is used under the
[Open Government Licence – Toronto](https://open.toronto.ca/open-data-licence/).
