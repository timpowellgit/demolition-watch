# Competitive and collaborative landscape

Public pages checked on **2026-12-04**. Scope: Toronto projects that publish
rental or development data. This is not a full market study; it is a
duplication check before building.

---

## Summary

| Project | Type | Data source | Alerts | Rental-demolition focus |
|---|---|---|---|---|
| torontopolis.ca | Independent data product | City open data, TTC GTFS, OSM | None visible | Indirect |
| RenovationWatch | Independent permit map | Building permits | None visible | Permits only |
| RenovictionsTO | Advocacy + tracker | Tenant reports | None visible | Renovictions, own-use, AGI |
| No Demovictions | Advocacy | None | Newsletter | Yes, but no data product |
| City AIC ward subscription | Government e-update | AIC | Email, ward-level | No |

No project was found offering **address-level, rental-specific application
alerts with source-document evidence**. That is the gap.

---

## torontopolis.ca

The closest existing product.

- 3,619 registered rental buildings, 328,000 rental units, 8,622 development
  applications, 960 property managers.
- Per-building pages with RentSafeTO inspection scores and deficiency details.
- Per-application pages searchable by address and ward, with stage.
- Walkability index computed from the City's pedestrian network and TTC GTFS.
- Explicitly non-affiliated with the City; uses OGL-Toronto data.
- States that its application data can be "a few weeks" behind the City.

**What it does better than we could at launch:** breadth of rental-building
context, inspection records, walkability, existing SEO surface.

**What it does not do:**

- No address subscription or change alert was visible on the public pages
  checked.
- No rental-demolition classification. An application is shown as an
  application, not as a threat to an existing tenancy.
- No unit counts or evidence extraction from planning documents.
- No public API or bulk dataset for reuse.

**Implication:** do not rebuild a general rental registry. Build the alerting
and evidence layer, and consider approaching the maintainer about reuse or
collaboration.

---

## RenovationWatch

`https://www.renovationwatch.ca/`

- A React map of building permit data for multi-unit rental buildings in
  Toronto.
- Purpose: give renters and tenant organisations quick access to past and
  current permit information.
- Complements planning applications rather than duplicating them.
- No visible alerting or subscription.

**Implication:** permits are a later-stage signal (renovation or demolition
already permitted). Useful as a confirmation layer in Phase 4, not as the
early-warning core.

---

## RenovictionsTO

`https://renovictionsto.com/`

- Documents renovictions, own-use evictions and above-guideline rent increases
  in Toronto.
- Has a map, tracker, reports and a tenant reporting form.
- Explicitly built around tenant organising and support.

**Implication:** the data is report-driven, not application-driven. It covers a
different legal mechanism (N13, N12, AGI) and depends on tenants knowing the
service exists — the same limitation the specification identifies. There is
potential to share tenant-reported notice dates, which is exactly the missing
input for measuring publication-versus-notification timing.

---

## No Demovictions

`https://www.nodemovictions.ca/`

- Toronto advocacy organisation opposing demovictions.
- Resources, events, election organising, newsletter.
- Not a data product.

**Implication:** a natural distribution and validation partner. They have the
audience and the language; we would have the data.

---

## City of Toronto AIC ward subscription

`https://www.toronto.ca/city-government/planning-development/application-information-centre/subscribe/`

- The City already emails subscribers about new Community Planning
  applications in selected wards.
- Ward-level, all application types, opt-in, email only.
- No rental filter, no address-level subscription, no machine-readable feed.

**Implication:** this weakens a naive "nobody tells tenants" pitch. The honest
pitch is: the City tells people at ward granularity, after they already know to
subscribe; we tell them at their own address, filter for rental risk, and keep
the evidence.

---

## What the differentiation actually is

1. **Address-level subscription**, not ward-level.
2. **Rental-specific classification**, with an explicit confidence level.
3. **Evidence attribution**: every material claim links to a source and a
   retrieval date.
4. **Open reusable infrastructure**: API, CSV, GeoJSON, source code.
5. **Change detection over time**, not a point-in-time snapshot.

Anything broader than that competes with Torontopolis on its home ground and
loses.
