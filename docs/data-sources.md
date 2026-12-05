# Data source register

Verified by direct request on **2026-12-04**. Every endpoint below is public
and unauthenticated unless marked otherwise.

---

## 1. AIC application layer (primary detection source)

The City's Application Information Centre map is backed by a public ArcGIS
FeatureServer. This is the best source for *new and changed* applications: it
is available the same day and needs no key.

**Base**

```
https://services3.arcgis.com/b9WvedVPoizGfvfD/ArcGIS/rest/services/COTGEO_IBMS_AIC_POINT/FeatureServer/0
```

**Capabilities:** `Query` only. Max 2,000 records per request; paginate with
`resultOffset`. Geometry is Web Mercator; attributes include WGS84 lat/long.

**Coverage caveat:** 15,486 records covering 7,417 folders versus 8,639 folders
in the open-data CSV. The layer is not a complete history (the AIC itself says
some closed applications may not appear). Use it for detection and current
state, and the CSV for backfill.

**Observed 2026-12-04:** latest submission 2026-12-02; 7,041 folders carry a
`FOLDERDESCRIPTION`; 2,173 folders cover more than one property. The same
folder appears once per property, which makes multi-address applications
matchable even when the CSV only carries the anchor address.

**Useful fields**

| Field | Meaning |
|---|---|
| `FOLDERRSN` | Stable folder identifier (integer) |
| `PROPERTYRSN` | Property identifier |
| `APPLICATION_NUMBER` | City application number, e.g. `25191175STE11OZ` |
| `FULL_ADDRESS` | Display address, e.g. `420 YONGE ST` |
| `APPLICATION_TYPE` | `Community planning`, `C of A`, `TLAB` |
| `FOLDERTYPE_DESC` | OPA/Rezoning, Site Plan, Minor Variance, etc. |
| `FOLDERDESCRIPTION` | Project description (Community planning only) |
| `STATUS_DESC` / `STATUS_GROUP` | Detailed status / `Open` or `Closed` |
| `SUBMIT_DATE` | Submission date (epoch ms, UTC) |
| `LATEST_MILESTONE` / `LATEST_MILESTONE_DATE` | Current stage and date |
| `LAST_MODIFIED_DATE` | Layer refresh timestamp |
| `LATITUDE` / `LONGITUDE` | WGS84 coordinates |
| `WARD_NAME` / `WARD_NUMBER` | Ward |
| `ASSIGNEDPLANNER`, `PLANNEREMAIL`, `PLANNERPHONE` | City planner contact |
| `AIC_ENCRYPTED_VALUE` | Encrypted token used by the public details page |

**Count**

```
GET .../0/query?where=1%3D1&returnCountOnly=true&f=json
→ 15486  (2026-12-04)
```

**Recent applications**

```
GET .../0/query
  ?where=SUBMIT_DATE%20%3E%3D%20DATE%20'2025-12-04'
  &outFields=FOLDERRSN,FULL_ADDRESS,APPLICATION_NUMBER,APPLICATION_TYPE,
             FOLDERTYPE_DESC,STATUS_DESC,SUBMIT_DATE,LATEST_MILESTONE
  &returnGeometry=false&resultRecordCount=2000&f=json
→ 2,134 rows / 1,571 unique folders
```

**Change detection**

Query by `FOLDERRSN` and compare the returned attributes with the stored
version. `LATEST_MILESTONE`, `LATEST_MILESTONE_DATE`, `STATUS_DESC` and
`FOLDERDESCRIPTION` are the fields that move. `LAST_MODIFIED_DATE` is a bulk
refresh timestamp, not a per-record edit time — do not use it as the change
signal.

**Public details page**

```
https://www.toronto.ca/city-government/planning-development/application-details/?id={FOLDERRSN}&pid={PROPERTYRSN}&title={slug}
```

Human-readable and browser-accessible. Its document list is loaded by the
gated API below.

---

## 2. AIC document API (blocked)

Observed in `/resources/fepe_aic/scripts/main1.0.0.js`:

```
POST https://api.toronto.ca/aic/getapplicationdetails
POST https://api.toronto.ca/aic/getapplicationattachments
POST https://api.toronto.ca/aic/getAICAttachment
```

Request body includes `folderRsn` (and `attachmentRsn` for downloads). Every
request must carry a `g-recaptcha-response` header from Google reCAPTCHA v3,
using the City's public site key. Without it: HTTP 400.

**Do not automate around this.** It is an explicit anti-bot control. The
correct route is a written request to City Planning / Open Data for API or bulk
access.

---

## 3. Development Applications (history and backfill)

**CKAN API**

```
https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action
```

**Package:** `development-applications`
(`0aa7e480-9b48-4919-98e0-6af7615b7809`)
**Licence:** Open Government Licence – Toronto
**Refresh:** daily
**Coverage:** community planning applications received 2008-01-01 to present;
active and inactive/closed.

**Datastore resource:** `8907d8ed-c515-4ce9-b674-9f8c6eefcf0d`
**CSV resource:** `77f8a66a-bd43-40e6-b6c9-12a2b03a5032`

**Observed 2026-12-04:** 26,713 rows, 8,639 unique application numbers,
latest submission 2026-11-05 (27 days behind the live AIC layer).

**Use in Phase 0.1:** this is the historical backfill and the corpus for the
recall benchmark. `OZ` rezonings are the review queue: 192 in 2025, of which
167 describe residential development.

**Key fields:** `APPLICATION_TYPE` (`OZ`, `SA`, `CD`, `SB`, `PL`),
`APPLICATION#`, `STREET_NUM`, `STREET_NAME`, `STREET_TYPE`,
`STREET_DIRECTION`, `POSTAL`, `DATE_SUBMITTED`, `STATUS`, `X`, `Y`,
`DESCRIPTION`, `FOLDERRSN`, `WARD_NUMBER`, `WARD_NAME`,
`COMMUNITY_MEETING_DATE`, `APPLICATION_URL`, `CONTACT_*`,
`PARENT_FOLDER_NUMBER`.

**Caveats**

- One application can appear on many rows (one per property).
- `X`/`Y` are projected MTM Zone 10 (NAD27, EPSG:7991) coordinates, not
  WGS84. Use the AIC layer's lat/long instead.
- `DESCRIPTION` is free text and usually does not mention rental or demolition.
- Rental Housing (`RH`) application numbers do not appear in this dataset at
  all (0 rows matching `RH`).

---

## 4. Apartment Building Registration (rental building reference)

**Package:** `apartment-building-registration`
(`2b98b3f3-4f3a-42a4-a4e9-b44d3026595a`)
**Datastore resource:** `3ad76a8c-0518-4df2-b94e-8c747d62f8c1`
**CSV resource:** `97b8b7a4-baca-49c7-915d-335322dbcf95`
**Licence:** Open Government Licence – Toronto

RentSafeTO / Apartment Building Standard register: buildings of 3+ storeys and
10+ units.

**Observed:** 3,611 buildings, 328,273 confirmed units, 25 wards.
Property types: 3,039 private, 328 TCHC, 241 social housing, 3 blank.

**Useful fields**

| Field | Notes |
|---|---|
| `SITE_ADDRESS` | Display address, may contain ranges (`181-183 GERRARD ST E`) |
| `RSN` | Building identifier |
| `CONFIRMED_UNITS` | Populated for all rows (the `NO_OF_UNITS` column is empty in the CSV) |
| `CONFIRMED_STOREYS`, `YEAR_BUILT` | Physical attributes |
| `PROP_MANAGEMENT_COMPANY_NAME` | Management company |
| `PROPERTY_TYPE` | `PRIVATE`, `TCHC`, `SOCIAL HOUSING` |
| `WARD` | Ward number |

**Caveats**

- Excludes buildings under 10 units and under 3 storeys.
- Current buildings only; demolished buildings disappear, so historical joins
  undercount.
- Address formats need normalisation (ranges, multiple numbers, suffixes).
- **Recall limit:** matching this register alone recovers only 39% of the 174
  approved rental demolitions, and 13% of cases below ten units. It is a
  useful signal, not a sufficient filter.

---

## 4a. Subsidized Housing Listings (supplementary tenure signal)

**Package:** `subsidized-housing-listings`
**Datastore resource:** `449a5cf0-af7d-43cc-bff9-4330008f1bd4`
**Refresh:** annually
**Licence:** Open Government Licence – Toronto

578 social and affordable housing buildings, split into street name and number
columns. Used as a supplementary signal for social-housing demolitions; it
adds little on its own (7 of the 174 known cases) but prevents a social
housing building being treated as unverified.

**Build the address as** `Building Street Number + Building Address`; the
dataset separates the number from the street name.

---

## 4b. Tenant Notification for Rent Reduction (evaluated, not used)

**Package:** `tenant-notification-for-rent-reduction`
**Refresh:** annually

119,864 rows for 2025, but only 92 rows have tenant notices mailed, because the
dataset covers every residential property with a property-tax change. It is
not a rental register and should not be used as one. Retained here so the
negative result is not re-investigated.

---

## 5. Demolition and Replacement of Rental Housing Units (approved truth set)

**Package:** `demolition-and-replacement-of-rental-housing-units`
(`ad64ef01-9ec5-4d24-8f54-a9d0318e4b8a`)
**Datastore resource:** `3ad8e86d-f166-4279-85e8-69b752248c16`
**Refresh:** quarterly
**Licence:** Open Government Licence – Toronto
**Coverage:** approved projects since 2017-01-01 with 6+ existing rental units.

**Observed:** 174 records; approvals by year 2017: 11, 2018: 6, 2019: 19,
2020: 12, 2021: 9, 2022: 23, 2023: 25, 2024: 28, 2025: 18, 2026: 23.

**Aggregate (2026-12-04):** 7,145 rental homes approved for demolition and
7,254 approved for replacement. Affordability bands: 4,343 affordable (61%),
2,303 mid-range (32%), 433 high-end (6%) demolished; 4,583 / 2,263 / 408
replaced. Wards with the most units demolished: 13 (1,628), 12 (1,095),
11 (548), 15 (518), 18 (450), 8 (404), 16 (391), 4 (338).

**Fields:** `IBMS Address`, `Address of Existing Rental Building`,
`RH File Number`, `City Council Approval Date`, `Link to Staff Report`,
`Amending Application Staff Report Link`, `Type`,
`Total Rental Homes for Demolition`, affordability bands,
`Total Rental Homes Replaced`, affordability bands,
`Date the Rental Demolition Permit was Issued`,
`Rental Homes Subject to Rental Demolition Permit(s)`.

**Caveats**

- Approved only — useless as an early signal.
- 6+ units only.
- Counts are text and need careful parsing.
- 10 records (all 2026, all `te`/`ny`) link directly to a staff-report PDF on
  `www.toronto.ca/legdocs/...`. These are robots-allowed and returned HTTP 200
  with valid PDFs on 2026-12-04. The other 164 link to
  `secure.toronto.ca/council/agenda-item.do`, which returns HTTP 403 to
  non-browser clients.

---

## 6. Building permits (primary existing-building signal)

Packages: `building-permits-active-permits`
(`108c2bd1-6945-46f6-af92-02f5658ee7f7`) and
`building-permits-cleared-permits`. Daily refresh, OGL-Toronto.

**Use in Phase 0.1:** addresses with a permit whose `STRUCTURE_TYPE` is
`Apartment Building` or `Multiple Unit Building` are treated as likely
multi-unit residential. This recovers 78% of the 174 approved rental
demolitions, compared with 39% for RentSafeTO. It also flags buildings that
have since been removed from the rental registry.

**Key fields:** `STREET_NUM`, `STREET_NAME`, `STREET_TYPE`,
`STREET_DIRECTION`, `APPLICATION_DATE`, `ISSUED_DATE`,
`DWELLING_UNITS_LOST`, `DWELLING_UNITS_CREATED`, `CURRENT_USE`,
`STRUCTURE_TYPE`, `DESCRIPTION`, `WORK`, `STATUS`.

**Caveat:** the cleared-permits dataset starts in 2017. A 1960s apartment
building with no permit since then will not appear, which is why permits alone
still miss 22% of known cases.

Related: `building-construction-demolition-violations`,
`multi-tenant-house-licences`, `short-term-rentals-registration`.

---

## 7. Council and committee records

`https://secure.toronto.ca/council/agenda-item.do?item=...` returns HTTP 403
to non-browser clients.

Planning background documents live under
`/legdocs/mmis/<year>/<committee>/bgrd/`. `robots.txt` disallows that path for
the committee codes `dg`, `ex`, `sv`, `sx`, `sy` and `sz` (2009–2026). **It does
not disallow `te`, `ny` or the other planning/community council codes.** Direct
`te`/`ny` staff-report PDFs returned HTTP 200 and valid PDFs on 2026-12-04, and
the 164 Isabella report contains the existing-unit, replacement-unit and
Tenant Assistance Plan details.

OLT decisions are published through CanLII
(`https://www.canlii.org/en/on/onlt/`), which returns HTTP 403 to non-browser
clients. The OLT site itself is readable but links out to CanLII for decisions.

Rule of thumb: fetch only paths that `robots.txt` explicitly allows for your
user agent, identify the crawler, rate-limit, and never touch the disallowed
committee codes. Treat the 403 agenda pages and CanLII as manual sources.

---

## 7a. Document access summary

| Source | Automated | Manual | Contains unit counts |
|---|---|---|---|
| AIC attachments | No (reCAPTCHA) | Yes (browser) | Yes — Housing Issues Report |
| Council staff reports (`te`, `ny`) | Yes, if the link is direct | Yes | Yes |
| Council staff reports (`dg`, `ex`, `sv`, `sx`, `sy`, `sz`) | No (`robots.txt`) | Yes | Yes |
| Council agenda pages | No (403) | Yes (browser) | Links to reports |
| OLT / CanLII decisions | No (403) | Yes (browser) | Sometimes |
| Developer-hosted documents | Sometimes | Yes | Sometimes |
| Rental demolition register | Yes | — | Yes, approved projects only |

Early documents (AIC attachments) still require a person to download and upload
the file. Late documents (committee staff reports) can be fetched directly where
`robots.txt` allows and the register supplies a PDF link. Record the URL,
retrieval time and reviewer either way.

---

## 8. Access and etiquette summary

| Source | Auth | Automated? | Licence | Notes |
|---|---|---|---|---|
| AIC ArcGIS layer | None | Yes | OGL-Toronto | Poll daily; observe rate limits; cache |
| Ontario CKAN API | None | Yes | OGL-Toronto | Use `package_show` + datastore dumps |
| AIC document API | reCAPTCHA | **No** | City copyright | Request access |
| Council agenda pages | None | **No** (403) | City copyright | Manual only |
| `legdocs` PDFs (`te`, `ny`) | None | Yes | City copyright | robots-allowed; direct links only |
| `legdocs` PDFs (other committees) | None | **No** (robots) | Third-party mixed | Do not fetch |
| CanLII / OLT decisions | None | **No** (403) | Publisher terms | Manual only |

**Attribution:** "Contains information licensed under the Open Government
Licence – Toronto."

**Identification:** set a descriptive `User-Agent` with a project URL and
contact address on every automated request.
