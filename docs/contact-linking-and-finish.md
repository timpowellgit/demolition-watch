# Contact linking: method, schema and finish criteria

Companion to [salvage-contact-continuation.md](salvage-contact-continuation.md).
That document says what to do; this one says how to decide, what to record, and
what "done" means. Written for the next agent picking this up cold.

## 0. December 5, 2026 checkpoint

The four-city salvage page and RSS are live. The next publication includes
[ten additional permit-to-business matches](https://github.com/timpowellgit/demolition-watch/pull/14)
and [four-city freshness checks](https://github.com/timpowellgit/demolition-watch/pull/15).
From 3,037 current and cleared permit/address records, a local snapshot
rendered 23 verified contacts on active permits, up from 13. One is the
awarded prime contractor for demolition. The other new matches are business
or project offices. The subcontractor on the awarded project is unknown.

The production database was backed up, the dump was restored into an isolated
PostgreSQL database, and migrations 8–10 were applied and verified on
production. Watch the [post-migration run](https://github.com/timpowellgit/demolition-watch/actions/runs/47581462061)
and the [newest publish](https://github.com/timpowellgit/demolition-watch/actions/runs/47582062354).
Superseded pending runs may be cancelled by the workflow's concurrency group.

```sh
repo=timpowellgit/demolition-watch
gh run list --repo "$repo" --workflow publish-free.yml --limit 5 \
  --json databaseId,headSha,status,conclusion,createdAt,event
site=https://demolition-watch.common-record.workers.dev
curl -fsS "$site/public/status.json" | jq '{generated_at,salvage_as_of,salvage_source_version}'
curl -fsS "$site/salvage" | rg 'Pre-Eng Contracting|Awarded demolition prime contractor'
curl -fsS "$site/salvage-feed.xml" | head -c 120
```

### Evidence from the contact pilot

| Permit or company | What the sources established | How to use it |
| --- | --- | --- |
| 721 Royal York Road, `25 261592 DEM` | The school board awarded the site-specific demolition contract to Pre-Eng Contracting on November 23. A company-authored letter supplies its generic phone and inbox. | Publish as **awarded prime contractor for demolition**. Use the award date for lead recency and retain the January permit issue date. [Award](https://tcdsb.bidsandtenders.ca/Module/Tenders/en/Tender/Detail/799e51df-6c36-4ea6-9dea-e5c600f3b1d7#Awarded) · [Business contact](https://www.tdsb.on.ca/portals/0/aboutus/facilityservices/docs/GSCSA_Letter_to_Neighbors.pdf#page=1) |
| 1972 Brimley Road, `26 277119 DEM` | The permit lists **1970 Brimley TP Corp.**, federal corporation `18156115`, CRA BN `794541649`. **1972 Brimley TP Corp.** also exists, with different IDs. | Use both as a negative-control fixture. Formatted strings and nearby address numbers can point to separate entities. The exact listed entity still has no verified contact route for this permit. [1970 corporation](https://ised-isde.canada.ca/cc/lgcy/api/corporations/18156115.json) · [1972 corporation](https://ised-isde.canada.ca/cc/lgcy/api/corporations/18156123.json) |
| 174 Church Street, `25 173961 DEM` | Toronto lists a numbered builder. Tera Vie has a portfolio entry and appeared in the public record for the same development. | Document the project association for follow-up. Verify current involvement before publishing a referral. The evidence establishes neither a corporate alias nor the demolition contractor. [Project page](https://teravie.ca/projects-174-church-st) · [Community Council](https://secure.toronto.ca/council/agenda-item.do?item=2026.EY30.4) |
| 2095 Keele Street and 123 Betty Ann Drive | The exact permit builders and addresses were found. No independent public contact route verified. | Keep the permits in the numbered-entity and property-company research sample. |

## 1. What "linked to a contact" means

A published contact is the end of a four-link chain. Each link needs its own
evidence; a strong link does not excuse a missing one.

```
exact site  →  project / phase  →  responsible party + role  →  published channel
```

Use this ladder and record the level on every row. Do not promote a row because
a higher level "seems likely".

| Level | Claim | Minimum evidence |
| --- | --- | --- |
| L0 | No route | Search recorded, nothing found. Publish nothing. |
| L1 | Site notice only | Residential Infill notice requirement; no business identified |
| L2 | Documented role at the site | City report, tribunal decision, award, or first-party notice naming the entity **for this address and phase** |
| L3 | Verified office channel for that role | L2 plus the entity's own published phone/email/form |
| L4 | Confirmed demolition contractor | L3 where the documented scope is demolition/deconstruction at this exact site and phase |

L3 and L4 are publishable as contacts. Record a documented prime award with
its exact role at L3 when subcontracting or on-site crew is unknown.

What does **not** establish a link, on its own:

- the builder named on a permit (that is a filing role, not the demolition crew);
- a shared consultant, architect or lawyer across two sites;
- a neighbouring address, or an unconfirmed intermediate number in a range;
- a phone number visible in Street View (stale, and often personal);
- a business-registry identity (proves the company exists, not its role here);
- a general "we are building at…" page that does not name the address.

## 2. Record format

Research stays in a local scratch JSONL file, one object per project. Only
verified rows reach `demolition_watch/salvage_project_contacts.json`.

```json
{
  "project_id": "viewmount-romar",
  "project_name": "Viewmount and Romar development",
  "permits": [{"number": "26 159834 DEM", "address": "12 ROMAR CRES", "issued": "2026-11-20", "scope": "exterior demolition"}],
  "phase": "demolition",
  "entity": {"name": "Osmington Gerofsky Development Corp.", "type": "named", "registry_id": null},
  "role": "Developer office",
  "level": "L3",
  "evidence": {"url": "https://www.toronto.ca/legdocs/...pdf#page=1", "date": "2025-10-14", "quote": "..."},
  "address_evidence": {"url": "https://www.toronto.ca/legdocs/...pdf#page=1"},
  "channel": {"type": "email", "value": "info@ogdc.ca", "source": "https://ogdc.ca/communities/viewmount/", "checked_on": "2026-12-05"},
  "outcome": "verified_office",
  "minutes": 25,
  "notes": "Eight parcels; intermediate numbers not assumed."
}
```

Rules:

- `permits` maps the **full exact permit number** to the normalised address.
  One permit maps to one primary contact; never duplicate a mapping.
- `evidence` and `channel.source` are separate URLs. One proves the role, the
  other proves the channel.
- `level`, `role`, `checked_on` and `minutes` are what make the pilot
  measurable. Do not omit them to save time.
- No personal names, personal numbers, personal emails, or unlisted addresses.
  Business channels only, and only those the organisation publishes.
- A numbered company may be published as the entity at L2; publishing its
  channel requires an L3 link to a named operating business or agency.

## 3. Pilot protocol (30 projects)

**Sample.** From `python -m demolition_watch salvage-refresh` output, take the
newest active permits with demolition scope, grouped into projects only where a
source establishes the grouping. Stratify roughly 10 / 10 / 10 by what the
permit shows: a named business, a numbered company, or blank. If a bucket is
short, fill from the next most recent and report the real mix.

**Per project, in this order.**

1. Pin the site: permit number, normalised address with direction, scope,
   issuance date. Check companion filings at the same exact address.
2. Establish the project and phase: City reports, council items, tribunal
   decisions, awards, first-party project pages. Record the phase.
3. Identify the responsible party and role. Prefer an explicit assignment of
   demolition/deconstruction at this site and phase. Otherwise record the
   documented developer, applicant, general contractor or project office **with
   its actual role** — never relabel it as the demolition contractor.
4. Resolve numbered entities through the site first. Registries (Ontario
   Business Registry, CBR, Ontario Builder Directory) confirm identity; WSIB
   clearance can confirm a trade name when a genuine CRA number exists. None of
   them establishes the role at this site.
5. Verify the channel independently from the entity's own site, project page or
   official directory listing. Record the channel URL and the date checked.
6. If nothing verifies, fall back to the Residential Infill notice guidance and
   record L1.

**Outcomes, counted two ways** — by unique project and by permit/address pair:

| Outcome | Meaning |
| --- | --- |
| `confirmed_contractor` | L4 |
| `awarded_prime` | L3, documented prime award for demolition |
| `verified_office` | L3, role explicitly stated |
| `notice_only` | L1 |
| `none` | L0 |

Also record: distinct reachable businesses, median minutes per project, and a
false-match log (address range, direction, stale record, wrong phase, shared
consultant). Compare new batches against the 23 sourced permit/address cards in the December 5 checkpoint. Report project counts separately because several permits can share a contact.

Automate a source when the observed yield, false matches, maintenance effort,
and reuse terms justify it. Increase identity coverage and project-contact
coverage as separate metrics.

## 4. Sources, and what each can prove

| Source | Can prove | Cannot prove |
| --- | --- | --- |
| Active/cleared permits (open data) | address, scope, dates | who will do the work |
| City staff reports, council items | developer, applicant, approvals, sometimes the entity behind a numbered company | the demolition crew |
| TO Bids awarded contracts | a named contractor and scope, if the award matches address and phase | that the same firm is on this permit |
| Ontario Business Registry / CBR | legal identity of a numbered company | role at the site |
| WSIB clearance | legal/trade name behind a number | project role |
| OADC member directory | that a firm does demolition | that it is on this job |
| First-party project pages / notices | role and often the office channel | crew-level detail |
| Residential Infill notice | that a builder must post contact on site | any contact the tracker may publish |
| Lobbyist Registry (open data) | a candidate connection between an address and an organisation | that the organisation is responsible for the work |

**Manual only:** search-only registries, general search engines, permit-status
pages, council agenda attachments, tribunal decisions. Use explicitly published APIs or bulk datasets according to their terms. **Never** bypass an
access control or scrape a gated source — see `AGENTS.md`.

## 5. Reusable contact resolver pilot

Use a local database first. Store each registration number as a string
qualified by issuing authority and identifier scheme. Preserve source URL,
retrieval timestamp, version, licence and reviewer. Model business identity,
the business's role at an exact municipal permit and work phase, and a public
office channel as separate claims.

Start with the federal [Corporations Canada API](https://ised-isde.canada.ca/site/corporations-canada/en/data-services)
for exact federal IDs or verified CRA BNs. Test [OpenCorporates Ontario](https://knowledge.opencorporates.com/knowledge-base/ca_on/)
for legal identity after confirming the intended use and licensing, and use the
[Toronto Lobbyist Registry](https://open.toronto.ca/dataset/lobbyist-registry/)
or [lobbyTO bulk data](https://lobbyto.ca/api) for site and organization
candidates. Name and address matches generate candidates for independent
verification. Exact job and role evidence still comes from awards, planning
records, notices and first-party project pages. Export only accepted links in
the tracker format. Retain public business channels only.

## 6. Publishing

- Add verified rows to `demolition_watch/salvage_project_contacts.json` using
  the fields already rendered by `demolition_watch/web/templates/salvage.html`
  (`project`, `role`, `business`, `phone`, `email`, `website`, `evidence`,
  `address_evidence`, `evidence_label`, `evidence_date`, `verified`, `permits`).
- `salvage.attach_project_contacts` publishes role-labelled `project_contacts`
  and a primary `project_contact`. The source JSON accepts a flat entry or a
  `contacts` list. Use `Demolition contractor` for verified crew scope and
  `Awarded prime contractor for demolition` for a documented prime award.
  Record a verified award date in `awarded_on`. Keep the permit's own issue date
  for RSS. Add `contact_source` when the phone or inbox is independently sourced
  and `form` when the organization provides a public inquiry form.
- Run `python -m unittest discover -s tests -p test_salvage.py`, then the full
  suite. Rebuild a local export and check: genuine additions, unchanged
  exact-address matches, rejected mismatches, role labels, working links, and
  absence of candidate/personal data.

## 7. Definition of done

**Deployment track**

- [ ] A publish run from `b73b627` or later completes.
- [ ] `/salvage` returns 200 and shows the contact filter.
- [ ] `/salvage-feed.xml` parses and matches the export's item count.
- [ ] `public/status.json` carries `salvage_as_of` and `salvage_source_version`.
- [ ] The deployed run ID, commit and snapshot dates are recorded in the handoff.
- [ ] The four-hourly permit check and the daily refresh both appear in run history.

**Enrichment track**

- [ ] 30 projects researched with the stratified sample recorded.
- [ ] Every row has level, role, evidence URL, channel source and checked date.
- [ ] Verified rows published; unverified rows left in the scratch file.
- [ ] Counts reported by project and by permit/address pair, against the baseline in the checkpoint.
- [ ] False-match log written up.
- [ ] A recommendation on which sources are worth maintaining as integrations.

## 8. Open decisions for the human

1. **Numbered companies** — publish the entity at L2 with no channel, or hide
   them until an L3 link exists?
2. **Permits-only dispatch** — if contact-only edits keep waiting behind the
   daily refresh, add a tested manual mode that regenerates the export without
   reimporting City sources.
