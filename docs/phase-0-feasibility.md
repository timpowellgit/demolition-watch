# Phase 0 — Data feasibility

**Date of assessment:** 2026-12-04
**Scope:** Toronto
**Question:** Can we build an automated, publicly accessible early-warning
system for rental properties facing demolition or redevelopment, using only
publicly accessible municipal data?

> **Follow-up:** [Phase 0.1](phase-0.1-detection.md) re-tested the detection and
> classification conclusions in this report against the City's 174 approved
> rental demolitions. It found that a RentSafeTO-only filter is too narrow
> (39% recall), that broader text signals perform much better (about 92%), and
> that reviewing every residential rezoning is the best high-recall queue.
> Read Phase 0.1 before acting on the MVP shape proposed here.

---

## Verdict

**Conditional go.** The detection layer is real, open, fresh and cheap to run.
The evidence layer — rental unit counts, demolition intent, and source
documents — is not openly automatable today.

That means the original MVP as specified is **not deliverable without either a
data-access arrangement with the City or a human review step**. A narrower MVP
*is* deliverable now and is still useful: it can tell a tenant "there is a
planning application at your address, here is what the City says about it, and
here is what we can and cannot confirm."

Two claims in the specification should not be repeated publicly until they are
measured:

- That City publication reliably precedes formal tenant notification.
- That rental unit counts can be extracted automatically from documents.

Everything below is based on live calls to City endpoints on 2026-12-04.
`scripts/verify_sources.py` reproduces the counts.

---

## 1. Structured application data is open, complete enough, and fresh

### The Application Information Centre has a public data layer

The AIC web page is a map application, not a document repository. Its map is
fed by a public ArcGIS FeatureServer:

```
https://services3.arcgis.com/b9WvedVPoizGfvfD/ArcGIS/rest/services/COTGEO_IBMS_AIC_POINT/FeatureServer/0
```

No key, no login, no reCAPTCHA. It exposes 15,486 active and recently closed
records with:

- application number, folder type and description
- full address, ward, planner contact
- submission date, latest milestone and milestone date
- decimal latitude and longitude (WGS84)
- IBMS folder and property identifiers

The layer's own metadata reported a last edit on 2026-12-04, the day of this
assessment. A record submitted on 2026-12-03 was present. This is the freshest
public surface for new applications.

### The open-data CSV is a month behind

The `development-applications` package on the Toronto Open Data Portal has
26,713 rows covering 8,639 unique application folders from 2008-01-04. It is
licensed under the Open Government Licence – Toronto and refreshes daily.

On 2026-12-04 its most recent submission date was **2026-11-05** — about 29
days behind the AIC layer. It remains the right source for historical backfill
and for stable bulk extracts, not for detection.

### Volume is manageable

In the twelve months to 2026-12-03 the AIC layer held **2,134 rows / 1,571
unique application folders**:

| Application family | Unique folders |
|---|---:|
| Committee of Adjustment | 1,189 |
| Community planning | 295 |
| Toronto Local Appeal Body | 87 |
| *Total (unique)* | *1,571* |

A daily diff is small. There is no scaling problem in ingestion.

### Licences permit reuse

Both the CSV and the ArcGIS layer contain City data published under the
[Open Government Licence – Toronto](https://open.toronto.ca/open-data-licence/).
The licence allows commercial and non-commercial reuse, including
redistribution, with the attribution statement:

> Contains information licensed under the Open Government Licence – Toronto.

It does **not** grant rights to personal information, third-party material, or
City marks. Source PDFs may contain third-party drawings and reports, so
republishing the PDFs themselves is a separate question from republishing
extracted facts.

---

## 2. Rental status cannot be read from the application record

This is the central finding of Phase 0.

### What "rental" looks like in structured data

The City's Rental Housing Demolition process is a separate application stream
under Chapter 667 of the Municipal Code. It is **not** a distinct
`APPLICATION_TYPE` or `FOLDERTYPE_DESC` in the AIC layer. The available folder
types are:

- OPA / Rezoning
- Site Plan Approval
- Minor Variance
- Application for Consent
- Subdivision Approval
- Condominium Approval
- Part Lot Control Exemption
- Toronto Local Appeal Body

A rental demolition proposal therefore arrives as an ordinary OPA, ZBA or site
plan application, with the rental-demolition file (an `RH` number) attached
behind the scenes.

### Recall test against the City's own approved list

The City publishes *Demolition and Replacement of Rental Housing Units*: 174
approved projects since 2017, including 69 approved since 2024. This is a
ground-truth list of rental demolition cases.

For those 69 recent approvals:

| Measure | Result |
|---|---:|
| An AIC application exists at the same address | 67 / 69 (97%) |
| An AIC application was submitted on or before approval | 65 / 69 (94%) |
| Median time from AIC submission to Council approval | **807 days** |
| Share taking more than 12 months | 78% |

So the applications are discoverable. The problem is classification, not
coverage.

### Description text has low recall

For the AIC folders matched to those known rental demolitions, 102 of 104 had
a populated description in the open-data CSV (the live AIC description field
was populated for 103). Keyword analysis of the CSV descriptions:

| Description contains | Folders |
|---|---:|
| "demoli*" | 11 |
| "rental" | 58 |
| both | 7 |
| neither | 42 |

Only about **7%** of known rental demolition applications describe themselves
as both rental and demolition. The live AIC description field is no better:
8 of 106 matched folders (7.5%) mention both. Examples of descriptions that
omit both:

- *119 Church St* — "Proposal for a 59 storey mixed-use building containing
  690 dwelling units..."
- *54 Glen Everest Rd* — "Development comprising of a 12-storey residential
  building with below grade parking."

A keyword classifier would miss most of the real cases. Anything that claims
to classify rental demolition from the structured feed alone is overstating
what the data supports.

### A rental building filter is possible, but incomplete

RentSafeTO's *Apartment Building Registration* dataset lists 3,611 registered
rental apartment buildings with 328,273 confirmed units, building age, ward,
property type (private / TCHC / social housing) and property manager.

Matching the trailing 12 months of applications against this register:

| Measure | Result |
|---|---:|
| Recent unique applications matched to a registered rental building | 44 / 1,571 (2.8%) |
| Distinct rental buildings touched | 46 |
| Confirmed units in those buildings | 7,074 |

This is a useful candidate filter, roughly **one property per week**, small
enough to review by hand. It is not a classifier: a matched application may be
a minor variance about a parking space, not a demolition.

It also has known blind spots:

- RentSafeTO only covers buildings of 3+ storeys and 10+ units. Small rental
  buildings, rooming houses and multi-tenant houses are invisible.
- Buildings already demolished are absent from the current register, which is
  why only 25% of the 2017–2026 approved rental demolition addresses still
  match it.
- Address formats differ: ranges (`181-183 GERRARD ST E`), multiple addresses
  (`75, 77, 83 MUTUAL ST`), unit suffixes and `A` suffixes all need
  normalisation.
- The AIC `X`/`Y` fields in the CSV are projected MTM Zone 10 (NAD27,
  EPSG:7991) coordinates, not WGS84. The ArcGIS layer's
  `LATITUDE`/`LONGITUDE` are easier and should be preferred.

---

## 3. Rental unit counts exist only after approval

The *Demolition and Replacement of Rental Housing Units* dataset is the only
structured source of unit counts. Its limitations are decisive:

- **Approved projects only.** It is a Council decision record, not an
  application register.
- **Quarterly refresh.** It lags the event by up to three months.
- **6+ units only.** Demolitions of 1–5 units are excluded.
- **Since 2017 only.**
- Counts are stored as text, sometimes with qualifiers, and include both
  "for demolition" and "replaced" figures plus affordability bands.

The dataset cannot support an early-warning product on its own. It is
backward-looking by design.

For the MVP, unit counts should be shown as **unknown** until a document or the
approved dataset supplies them. The specification's "existing rental unit
count" and "proposed rental unit demolitions" fields cannot be populated
reliably at application time from open data.

---

## 4. Documents are not automatically accessible

The specification assumes a PDF pipeline with OCR and LLM extraction. That
pipeline has no lawful unattended entry point today.

### AIC document API is reCAPTCHA-gated

The application details page calls:

```
POST https://api.toronto.ca/aic/getapplicationdetails
POST https://api.toronto.ca/aic/getapplicationattachments
POST https://api.toronto.ca/aic/getAICAttachment
```

Each request requires a `g-recaptcha-response` header produced by Google
reCAPTCHA v3, using the site key embedded in the City's page. Without a token
the endpoints return HTTP 400. A real browser obtains the token invisibly; a
server-side worker cannot, and automating around it would defeat the control.

### Council pages block non-browser clients

`https://secure.toronto.ca/council/agenda-item.do?item=...` returned HTTP 403
to every non-browser request attempted, including with a browser user agent.
Staff reports and committee agendas are readable by a human but not fetchable
by a pipeline.

### robots.txt disallows the useful directories

`https://www.toronto.ca/robots.txt` disallows `/legdocs/mmis/*/bgrd/` for every
year from 2009 to 2026. That is precisely where planning background documents
and staff reports live. The exclusion is explicit.

### Consequence

- Do not build a scraper for AIC attachments or Council pages.
- Ask the City for an API, a bulk export, or permission. The data owner is
  City Planning (AIC) and the Open Data team.
- Until then, document-level extraction must be human-in-the-loop: a reviewer
  opens the AIC page, downloads the housing issues report or planning
  rationale, and records the evidence with a URL and retrieval date.

This does not kill the project. It changes the unit economics: roughly 40–60
candidate properties a year, each needing a few minutes of review, is a
volunteer-scale workflow rather than a fully automated one.

---

## 5. Timing: publication is fast, notification is unmeasured

### Publication

- AIC layer record for an application submitted 2026-12-03 was visible on
  2026-12-04.
- Layer metadata showed a last edit on 2026-12-04.
- The open-data CSV was 29 days behind.

This supports a same-day or next-day detection claim for the AIC layer. It does
not establish the exact moment a record first appeared; that requires daily
snapshots. A one-line daily snapshot job should start on day one of Phase 1 so
the claim is measured rather than assumed.

### Approval

Median submission-to-Council-approval time for recent rental demolitions was
**807 days**, with 78% taking more than a year. Against the approved-only
dataset, the early-warning window is therefore measured in years, not weeks.
That is the strongest argument for the project.

### Tenant notification

No public dataset records when a landlord notified affected tenants, or whether
notification preceded the City's publication. The Residential Tenancies Act and
Chapter 667 create obligations, but compliance is not published.

The specification says the early-warning proposition "should not be considered
validated until publication timing has been measured." That remains true. The
only credible ways to close it:

1. A prospective study: collect tenant reports of notice dates through partner
   tenant organisations and compare with AIC first-seen dates.
2. Access to Landlord and Tenant Board application data, if legally reusable.
3. Interviews with City rental housing staff about the screening and
   circulation sequence.

Until one of those exists, public messaging should say "the City has received
an application" — never "you have been notified" or "you must move out."

---

## 6. What already exists

| Project | What it does | Overlap | Gap left for us |
|---|---|---|---|
| [torontopolis.ca](https://torontopolis.ca/) | 3,619 rental buildings, 8,622 development applications, per-address and per-ward pages, inspection scores | High on browse and map | No address subscriptions, no rental-demolition classification, no unit-level evidence, no change alerts |
| [RenovationWatch](https://www.renovationwatch.ca/) | Map of building permits for multi-unit rental buildings | Medium on buildings | Permits, not planning applications; no alerts |
| [RenovictionsTO](https://renovictionsto.com/) | Crowdsourced renoviction, own-use eviction and AGI tracking | Medium on displacement | Depends on tenant reports; not application-led |
| [No Demovictions](https://www.nodemovictions.ca/) | Advocacy, resources, election organising | Low on data | Not a data product |
| City AIC ward subscription | Email updates for new Community Planning applications in chosen wards | Medium on alerts | Ward-level, all applications, no rental filter, no address-level subscription |

The genuine gap is not "a map of applications". It is **address-level,
rental-specific, evidence-backed alerting**, plus an open dataset others can
reuse. Torontopolis is the closest neighbour and should be treated as a
potential collaborator, not a competitor.

---

## 7. Recommended MVP, revised

Build the smallest thing that is honest and useful:

**In scope now**

1. Daily ingestion of the AIC ArcGIS layer, with versioned snapshots.
2. Historical backfill from the open-data CSV (2008 onward).
3. RentSafeTO building register as the rental-property reference layer.
4. Candidate detection: application address matches a registered rental
   building. Label these "possible" until reviewed.
5. Human review queue for candidates: confirm demolition intent from the AIC
   page and record evidence URL, reviewer, date and confidence.
6. Address search, property pages, map, timelines and aggregate statistics.
7. Email subscriptions to an address, with alerts for new applications and
   material status changes.
8. Approved rental demolition history from the quarterly dataset, clearly
   labelled as approved, with unit counts.
9. Public API and CSV/GeoJSON exports.

**Out of scope until access exists**

- Automated PDF download, OCR and LLM extraction.
- Unit counts at application time.
- Claims about tenant notification timing.
- Nationwide expansion.

**Ops shape**

A single Python ingestion job on a daily schedule, PostgreSQL + PostGIS, a
static frontend with a small API, and object storage only for documents a
reviewer has manually captured. No Kubernetes, no queue, no microservices.

---

## 8. Open questions and how to close them

| Question | Status | How to close |
|---|---|---|
| How fast does an application appear after submission? | Same/next day observed, n=1 | Daily snapshot job; measure first-seen minus submit date over 90 days |
| Does publication precede tenant notice? | Unknown | Prospective tenant-report study with partner organisations; LTB data if reusable |
| Are rental demolitions explicitly classified? | No | Requires RH file linkage; request from City or manual review |
| Are historical records complete? | Partial | AIC covers active and some closed; CSV covers 2008+; approved list covers 2017+ and 6+ units |
| Are unit counts available without extraction? | Only after approval | City data request; otherwise manual document review |
| What are the automated access terms? | Restrictive | Written request to City Planning and Open Data |
| How accurate is address matching? | 2.8% of applications match a registered building; 94% of known RH cases found | Improve normalisation; test against a labelled sample |
| Do existing platforms already alert? | No address-level rental alerts found | Re-check quarterly; approach Torontopolis |

---

## 9. Risks

1. **Access risk.** The most valuable fields sit behind reCAPTCHA or Council
   pages. A City request may take months or be refused.
2. **Classification risk.** Without documents, "possible rental demolition"
   will include false positives. The UI must distinguish "possible" from
   "confirmed" at every level.
3. **Coverage risk.** RentSafeTO misses small rentals, which are often where
   the most vulnerable tenants live.
4. **Harm risk.** Telling a tenant their building is "being demolished" when
   an application is merely a parking variance could cause panic. Language and
   confidence display are safety-critical.
5. **Legal risk.** Republishing third-party drawings or personal information
   in documents is not covered by the open licence.
6. **Sustainability risk.** A volunteer review queue can rot. Budget for it or
   secure data access.

---

## 10. Bottom line

The City publishes enough to know that an application exists, where it is, and
how it is progressing, within about a day. It does not publish enough to know,
reliably and automatically, that the application is a rental demolition or how
many units are affected.

Build the detection and alerting layer now. Treat rental classification and
unit counts as a reviewed, evidence-backed layer that improves over time. Open
a conversation with City Planning on day one, because the difference between a
useful product and a partial one is document access.
