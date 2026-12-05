# Draft request to the City of Toronto

**Purpose:** open a conversation about access to the data the project cannot
automate lawfully. Send to City Planning (AIC) and the Open Data team; copy the
Rental Housing unit.

Suggested contacts:

- `developmentreview@toronto.ca` — Application Information Centre
- `communitypolicy@toronto.ca` — Rental Housing Demolition programme
- Open Data team via the contact on `open.toronto.ca`

---

## Subject

Request for API or bulk access to Application Information Centre records and
rental housing demolition file linkage

## Body

Hello,

I am building Demolition Watch, an independent, non-commercial, open-source
project that helps Toronto tenants find out when a development application has
been submitted for their building. The project uses City open data under the
Open Government Licence – Toronto and is not affiliated with the City.

I have two requests.

**1. Structured access to application documents.**

The Application Information Centre detail pages load attachments through
`api.toronto.ca/aic/getapplicationattachments`, which requires a reCAPTCHA
token. That is appropriate for interactive use, but it means an unattended,
non-commercial public-interest service cannot retrieve the housing issues
report or planning rationale that explain whether an application affects
rental housing.

Is there an approved way to access these documents in bulk — an API key, a
periodic export, or a data-sharing agreement? I am happy to be rate-limited,
to identify the service clearly, and to cache rather than re-fetch.

**2. Linkage between AIC applications and Rental Housing (RH) files.**

A rental demolition proposal currently appears in the AIC as an ordinary OPA,
ZBA or site plan application. The RH file number is not exposed, and the
published *Demolition and Replacement of Rental Housing Units* dataset contains
only approved projects of 6+ units, quarterly.

Could the AIC layer expose the related RH file number, or could the RH dataset
include applications under review, not just approvals? Even a flag for
"rental housing demolition application received" would let the project
distinguish a genuine displacement risk from a parking variance.

**What I am not asking for**

- Personal information about tenants or applicants.
- Permission to republish third-party drawings or reports.
- Any bypass of existing access controls.

**What the project will do**

- Attribute the City and link to the licence on every page and export.
- Publish only facts that can be traced to a City source.
- Keep unknown values null, and label unverified cases as possible rather than
  confirmed.
- State clearly that an application is not an approval, an eviction notice, or
  an obligation to leave.

I am happy to provide a short demo, the Phase 0 findings, or a technical note
on the intended access pattern. Thank you for considering this.

Kind regards,

[Name]
[Project URL]
[Email]
