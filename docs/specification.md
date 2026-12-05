# Demolition Watch — Technical Project Specification

> Captured 2026-12-04. This is the original brief, kept verbatim for reference.
> The Phase 0 findings and decision record supersede parts of it; see
> [phase-0-feasibility.md](phase-0-feasibility.md) and
> [decisions/0001](decisions/0001-data-access-and-mvp-shape.md).

## 1. Overview

Demolition Watch is an independent, open-source, public-interest technology project that monitors municipal development applications to identify rental properties facing potential demolition, redevelopment or tenant displacement.

The initial geographic scope is Toronto, with the architecture designed to support additional Canadian municipalities.

The project aims to transform fragmented municipal records into an accessible, continuously updated information and early-warning system for current and prospective tenants.

## 2. Problem Statement

Landlords and developers may submit municipal redevelopment applications before affected tenants receive formal notification.

Although these applications are publicly accessible, tenants must actively monitor municipal planning portals, navigate complex documents and understand planning terminology to identify developments affecting their homes.

Prospective tenants may also sign leases without knowing that a property is subject to a redevelopment proposal.

Existing Canadian initiatives provide eviction tracking, building permit information and rental property intelligence. Our proposed differentiation is:

- Automated and continuous detection of new applications.
- Identification of rental housing affected by redevelopment.
- Proactive address-based notifications.
- Accessible, evidence-backed summaries of planning documents.
- Open, reusable housing intelligence infrastructure.

## 3. Project Constraints

- Must be independently buildable and deployable without institutional partnerships.
- Must rely initially on publicly accessible data.
- No dependency on crowdsourced information or tenant participation for data collection.
- Minimal operational and infrastructure costs.
- Highly automated data ingestion, processing and publication.
- No collection or publication of unnecessary personal information.
- Open-source and nonprofit-oriented.

## 4. Data Sources

### Primary sources

- Toronto Application Information Centre
  https://www.toronto.ca/city-government/planning-development/application-information-centre/
- Toronto Open Data Portal
  https://open.toronto.ca/
- RentSafeTO rental building records.
- Rental housing demolition and conversion applications.
- Municipal development applications, planning reports and supporting documents.

### Secondary sources

- Toronto building permit records.
- Renovation licence records.
- Municipal council decisions.
- Public consultation notices.
- Ontario Landlord and Tenant Board decisions, where relevant and legally reusable.

### Existing initiatives to evaluate

- RenovationWatch — https://renovationwatch.ca/
- RenovictionsTO — https://renovictionsto.com/
- No Demovictions — https://www.nodemovictions.ca/
- Torontopolis — https://torontopolis.ca/

These should be evaluated for overlapping functionality, potential data reuse and gaps in coverage before implementation.

## 5. System Architecture

```text
Municipal Data Sources
         |
         v
Scheduled Ingestion Workers
         |
         v
Raw Document Storage
         |
         v
Document Processing / OCR
         |
         v
Structured Information Extraction
         |
         v
Validation / Entity Resolution
         |
         v
PostgreSQL + PostGIS
         |
         +----------------------+
         |                      |
         v                      v
Public API              Change Detection
         |                      |
         v                      v
Website / Map           Notification Service
```

## 6. Data Ingestion

Implement scheduled ingestion workers responsible for:

- Retrieving municipal development application records.
- Detecting newly published applications.
- Detecting changes to existing applications.
- Downloading associated documents.
- Maintaining historical versions.
- Recording source URLs and retrieval timestamps.
- Handling retries, duplicate records and ingestion failures.

Prefer structured municipal APIs and downloadable datasets over web scraping wherever possible.

Ingestion should be idempotent and support historical backfills.

Initial polling frequency: daily, configurable per source.

## 7. Document Processing

Development application documents may contain relevant information that is not represented in structured municipal datasets.

Implement a document processing pipeline supporting:

- PDF text extraction.
- OCR fallback for scanned documents.
- Document classification.
- Structured LLM-based information extraction.
- Address normalization.
- Property and application entity resolution.
- Evidence attribution.
- Confidence scoring and validation.

### Information to extract

- Application identifier.
- Property address.
- Geographic coordinates.
- Application submission date.
- First observed publication date.
- Application type.
- Existing building use.
- Existing rental unit count.
- Proposed rental unit demolitions.
- Proposed replacement rental units.
- Proposed development description.
- Developer and applicant organizations.
- Application status.
- Public consultation dates.
- Municipal decisions.
- Supporting document references.

Unknown values must remain null rather than being inferred without evidence.

Every material extracted claim should retain a reference to its supporting source document.

## 8. Data Model

### Core entities

| Entity | Description |
|---|---|
| Property | Normalized address and geographic information |
| Application | Municipal development or demolition application |
| Document | Original source document and metadata |
| Extraction | Structured information extracted from documents |
| Organization | Developer, applicant or documented corporate owner |
| Event | Application submission, update, consultation or decision |
| Subscription | User subscription to an address or geographic area |
| Notification | Generated alert and delivery status |

### Design requirements

- A property may have multiple applications.
- An application may affect multiple properties.
- Application histories must be preserved.
- Documents and extracted information must be versioned.
- Source provenance must be retained.
- Geospatial queries must be supported.
- Application submission, publication and ingestion dates must remain distinct.

## 9. Public Website

The initial website should provide:

### Address search

Allow users to search for a property and discover associated redevelopment applications.

### Interactive map

Display properties with identified rental demolition or redevelopment proposals.

Support filtering by:

- Application status.
- Application type.
- Submission date.
- Neighbourhood.
- Number of rental units affected.

### Individual property pages

Generate permanent, search-engine-indexable pages containing:

- Property address.
- Application summary.
- Existing rental units affected, where documented.
- Current application status.
- Historical timeline.
- Original municipal documents.
- Upcoming consultation dates.
- Relevant tenant rights resources.
- Address subscription functionality.

### Public dashboard

Display aggregate statistics, including:

- Active rental demolition proposals.
- Proposed rental unit losses.
- Replacement rental units proposed.
- Recently submitted applications.
- Geographic distribution of applications.
- Historical trends.

Distinguish proposed demolitions from approved demolitions and completed demolitions.

## 10. Notification System

### MVP

- Address-based email subscriptions.
- Notifications for newly detected applications.
- Notifications for material application updates.
- Public RSS feed.
- Weekly digest of newly identified applications.

### Future distribution channels

A key limitation of subscription-based alerts is that affected tenants may not know the service exists.

Future functionality may include:

- Automatically generated printable building notices.
- Automated notifications to municipal councillors.
- Neighbourhood-specific public feeds.
- Notifications to relevant tenant organizations.
- Print-and-mail service integration.
- Building-specific QR codes.

Physical notification mechanisms are outside the initial MVP.

## 11. Public API and Open Data

Expose documented public endpoints for:

```text
GET /properties
GET /properties/{id}
GET /applications
GET /applications/{id}
GET /applications/{id}/events
GET /applications/recent
GET /statistics
GET /feed
```

Provide downloadable CSV and GeoJSON datasets where source licensing permits redistribution.

The long-term objective is to provide reusable infrastructure for researchers, journalists, tenant organizations and other housing technology projects.

## 12. Proposed Technology Stack

| Component | Technology |
|---|---|
| Ingestion and processing | Python |
| Scheduling | GitHub Actions |
| Structured validation | Pydantic |
| PDF processing | PyMuPDF |
| Information extraction | LLM structured outputs |
| Database | PostgreSQL |
| Geospatial queries | PostGIS |
| API | FastAPI |
| Frontend | Astro or Next.js |
| Mapping | MapLibre GL JS |
| Map data | OpenStreetMap |
| Document storage | S3-compatible object storage |
| Frontend hosting | Cloudflare Pages |
| Repository | GitHub |
| Email delivery | Transactional email provider |

Avoid unnecessary infrastructure complexity. A single repository and modular Python processing pipeline should be sufficient initially.

## 13. Implementation Phases

### Phase 0 — Data feasibility

- Identify exact municipal datasets and API endpoints.
- Inspect available schemas and documentation.
- Download historical development applications.
- Identify rental demolition applications programmatically.
- Inspect associated planning documents.
- Verify source licensing and automated access conditions.
- Compare application publication timing with tenant notification requirements.
- Evaluate overlap with existing Canadian initiatives.

### Phase 1 — Data pipeline

- Implement ingestion workers.
- Backfill at least 12 months of available records.
- Implement document processing and extraction.
- Normalize property addresses.
- Implement application classification.
- Store historical versions and source provenance.
- Manually validate a representative sample of applications.

### Phase 2 — Public MVP

- Implement address search.
- Implement interactive map.
- Generate individual property pages.
- Publish application timelines and supporting documents.
- Implement aggregate statistics.
- Deploy public website.
- Publish source code.

### Phase 3 — Notifications

- Implement address subscriptions.
- Implement application change detection.
- Send automated email notifications.
- Publish RSS feeds and weekly summaries.
- Generate printable property-specific notices.

### Phase 4 — Expansion

- Add renovation licence monitoring.
- Add additional displacement-related application categories.
- Integrate additional municipal datasets.
- Expand to other Canadian municipalities.
- Publish recurring housing research reports.
- Investigate physical notification delivery.

## 14. MVP Acceptance Criteria

The MVP is considered complete when:

- Municipal applications are automatically ingested daily.
- Relevant rental demolition applications are identified and classified.
- Historical applications are searchable by address.
- Extracted information is traceable to original documents.
- Properties can be displayed on an interactive map.
- Application changes are recorded historically.
- Users can subscribe to notifications for specific properties.
- The system operates without requiring manual daily maintenance.
- Data limitations and uncertainty are clearly communicated.

## 15. Risks and Open Questions

- How quickly do municipal applications become publicly accessible after submission?
- Does publication consistently precede formal tenant notification?
- Are rental demolition applications explicitly classified in structured datasets?
- How complete and reliable are historical records?
- Are rental unit counts available without document extraction?
- What restrictions apply to automated retrieval and republication?
- How accurately can addresses be matched across municipal datasets?
- Do existing Canadian platforms already provide equivalent automated notifications?

These questions must be investigated during Phase 0. The early-warning proposition should not be considered validated until publication timing has been measured.

The system must not imply that an application constitutes an approved demolition, a lawful eviction notice or an obligation for tenants to leave.

## 16. Long-Term Vision

Demolition Watch could become the first product within a broader independent housing intelligence initiative.

Future projects could include corporate landlord accountability, rental housing loss monitoring, housing subsidy transparency, tenant rights infrastructure and public-interest housing research.

The initial objective, however, is deliberately narrow:

**Build a reliable, automated, publicly accessible database of Toronto rental properties affected by proposed demolition and redevelopment, with actionable notifications for affected residents.**
