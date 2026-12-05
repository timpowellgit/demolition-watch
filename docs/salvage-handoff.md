# Brick salvage tracker handoff

For the current release verification and the next contractor research batch,
start with the [deployment and contact continuation](salvage-contact-continuation.md).

## Latest checkpoint

[PR 12](https://github.com/timpowellgit/demolition-watch/pull/12) passed the
test and image checks and merged at `b73b627`. Its
[publication run](https://github.com/timpowellgit/demolition-watch/actions/runs/47549825069)
was pending behind the earlier full refresh at handoff. Start with those
two runs and confirm whether the production page serves the new contact
filter. The local preview at `http://localhost:8809/salvage` was browser
tested for 11 filtered referrals over 90 days and a separate 361-record
cleared list. The full export contained 748 salvage permit/address records,
seven early planning leads, 36 RSS items and 16,314 total assets. The
isolated suite ran 92 tests with four data-dependent skips.

The public-record branch now wires active and cleared permits into the
tracker, with a default filter for active leads. It shows the City closure
date, reported floor area, scope, separate material mention types,
address-matched companion permits, Heritage Register status, matched
RentSafeTO year/storeys, and a separate list of early planning proposals.
Three sourced project-office referrals cover eleven active permit/address
pairs. The contact filter shows verified referrals and the contact guide
works for any lead. There are no accounts, private notes, visitor logs, or
road closure integrations.

Remaining, if desired: full observed status history across snapshots, exact
building footprint/height matching, and systematic finding of public reuse
plans or named demolition subcontractors. Display the source roles and
documented evidence; a business identity, proposal, or size never establishes
salvage availability or permission. Do not let these optional ideas gate
the working tracker.

## User decisions

Share an ordinary public URL with the person doing salvage. Keep the tracker
free, with no registration, visitor history, or private notes workflow. Skip
street closures. The priority is finding someone who can connect the salvager
to the actual demolition contractor. An Ontario numbered company, the builder
on a permit, the general contractor, and the demolition subcontractor are
different things. Preserve those distinctions in the product. Do not contact
anyone, publish personal details, buy registry documents, or scrape gated
City material.

## Repository and release state

- Repository: [timpowellgit/demolition-watch](https://github.com/timpowellgit/demolition-watch).
  This work uses the `demolition-watch-free-release` worktree. The similarly
  named `Documents/ChatGPT/demolition-watch` directory is an empty checkout.
- [PR 11](https://github.com/timpowellgit/demolition-watch/pull/11) merged the
  first salvage page and its RSS feed. At this checkpoint the first production
  [publish run](https://github.com/timpowellgit/demolition-watch/actions/runs/47547665227)
  was still in the rental ingestion step and the public salvage URL returned
  404. Recheck the run and the public route before claiming release. Three
  existing feeds changed and the remote row-by-row import can take a while.
  Keep the existing publication guards and avoid overlapping deploys.
- The follow-up on `codex/salvage-public-records` merged in PR 12. It wires
  the cleared feed and tested extraction for scope, material context, reported
  demolition area, and cleared dates into the public page.

## Architecture

`demolition_watch/salvage.py` makes an allowlisted public snapshot in
`DW_DATA_DIR/salvage-public.json`. The CLI entry point is
`python -m demolition_watch salvage-refresh`. The local FastAPI app and
`web/export.py` consume the same snapshot and Jinja templates. The static
export adds `/salvage` and `/salvage-feed.xml`. Map and filters run in the
browser using MapLibre and dedicated salvage JS/CSS. Street View links open
Google Maps with a public coordinate, with no paid API. Saved permit IDs are
already local to the browser and are optional.

`.github/workflows/publish-free.yml` publishes with Wrangler and personal
1Password injection. It checks all four cities and Toronto's cleared records
at minute 17 every four hours. The normal full refresh is at 05:23 UTC. An unchanged
extra check skips the deploy. A changed extra check skips the rental import
but still needs a fresh, successful rental snapshot to render the site.
Credentials stay in the existing deployment vault, with no new provider
or paid services.

The initial source sample contained 387 recent active permit records, 382
usable municipal address points, 67 clearly identified builder businesses,
11 brick or masonry mentions, and 36 recently issued RSS items. These are
observed counts, not fixed expectations.

## Public sources and data joins

- Active and cleared Toronto Building datasets use CKAN. Search both
  `WORK` and `PERMIT_TYPE` for demolition, then restrict the records to the
  actual permit/work type. `Demolition Folder (DM)` and `Interior Demolition`
  are observed values. The cleared feed provides closed/cancelled records
  by `COMPLETED_DATE`, which is a City record date rather than a verified
  demolition date.
- Permit `GEO_ID` joins to municipal `ADDRESS_POINT_ID`, not `ADDRESS_ID`.
  Verified on exact real addresses. Keep the exact address check, including
  direction. For related permits, the active CKAN resource accepts a list
  filter on `GEO_ID`. Only identify other permits at the same address.
- The City [describes GFA in square metres](https://open.toronto.ca/exploring-cleared-building-permits/).
  A positive `DEMOLITION` field is permit floor area, not footprint, brick
  quantity, or condition. Do not use zero as evidence of size.
- [Heritage API](https://gis.toronto.ca/arcgis/rest/services/cot_geospatial11/FeatureServer/56)
  exposes `ADDRESS`, `STATUS`, `BYLAW`, and free-text `DETAILS`. Exact
  address matches can supply status. Do not infer construction year from
  an arbitrary year in `DETAILS`. Existing RentSafeTO rows can supply documented
  year and storeys for matching rental buildings. Use the
  [3D Massing catalogue](https://open.toronto.ca/dataset/3d-massing/) as a
  reference. Its dated ZIPs are large, and geometry is not a substitute for
  the portion the permit covers.
- Planning applications are already in the rental database. Detect explicit
  proposals to demolish using public descriptions. Keep early leads separate
  from permits and link to source records. Do not automate attachment
  scraping or use the City planning record as proof of a pickup date.
- [TO Bids awarded contracts](https://open.toronto.ca/dataset/tobids-awarded-contracts/)
  includes a description, document number, and nested award/supplier data.
  Sample demolition hits included multi-trade contracts and general
  construction. Even an exact site match may only identify the prime
  contractor. Don't export buyer contacts, supplier addresses, raw award
  payloads, or a guessed demolition subcontractor.

## Contractor contact investigation

Two independent research passes examined registry and permit routes. In the
387 active permit/address sample, 225 permit builder fields were blank, 11
named numbered companies, 56 named identifiable business entities, and 95
could not be safely classified as incorporated businesses. Related permits
yielded one alternate identifiable builder among 40 blank records and zero
among 11 numbered records. A 60-name licence match yielded no usable contact.
A public award test found zero exact site matches in 27 demolition-titled
awards. These checks do not establish universal coverage.

The leads that did resolve were address-specific, corroborated by public
planning or agency records and the organization's own public contact page:

- **Viewmount and Romar:** City Council CC33.15 connects the numbered
  applicants to OGDC and the exact eight houses. The developer's public
  project page gives its office contact. [City evidence](https://www.toronto.ca/legdocs/mmis/2025/cc/bgrd/backgroundfile-258909.pdf#page=1) · [Developer](https://ogdc.ca/communities/viewmount/).
- **33 Henning:** the published planning report identifies Madison Group
  as applicant/agent for the development and 27 Henning Avenue Limited as
  owner. [Planning evidence](https://www.toronto.ca/legdocs/mmis/2023/ny/bgrd/backgroundfile-239512.pdf#page=19) · [Business office](https://madisongroup.ca/contact/).
- **14 and 16 Nipigon:** the permit descriptions explicitly name the
  Yonge North Subway Extension. [Metrolinx project contact](https://www.metrolinx.com/en/projects-and-programs/yonge-north-subway-extension/yonge-north-subway-extension-contact-us).
  Notices about work at 8 and 10 Nipigon don't identify the crew for 14 and 16.

Source-curated referrals live in `demolition_watch/salvage_project_contacts.json`.
Each requires the permit number and normalized address to match, and records
the checked date, role, evidence, and generic business channel. A historical
example of a verifiable demolition/deconstruction firm is
[CreateTO's 1113 Dundas project](https://createto.ca/projects/1113-1117-dundas-street-west)
plus the same address in [the contractor's portfolio](https://www.ouroborosdecon.com/).
This is evidence for that completed job only.

For a future offline investigation, the
[Toronto Lobbyist Registry open dataset](https://open.toronto.ca/dataset/lobbyist-registry/)
contains record SM34740 linking an exact Viewmount address range to OGDC.
Use exact addresses and organization names as research leads and corroborate
with independent project records. Omit all registrant names and personal
contacts. Direct Google and registry searches were manual research only.

### Contact playbook

1. For qualifying house demolitions, check the street-facing
   [Toronto Residential Infill Public Notice](https://www.toronto.ca/services-payments/building-construction/building-permit/forms-documents-additional-resources/complain-about-construction-issues/residential-infill-construction/residential-infill-public-notice/).
   The City's demolition-only sample has a builder company name, business
   phone and email. Use the sign to ask for the demolition contractor or
   site contact. No public bulk feed for notice contents was established.
2. For a numbered company, search the exact legal name or appropriate
   registry identifier in the [Ontario Business Registry](https://www.ontario.ca/page/ontario-business-registry)
   or [Canada's Business Registries](https://ised-isde.canada.ca/cbr-rec/faq).
   The latter's terms prohibit automated searches. A CRA Business Number,
   corporation number, and building permit number are separate identifiers.
   Registry identity is not a project contact. Official filing contact or
   email is excluded from public Ontario lookup.
3. Try the exact legal name in the [Ontario Builder Directory](https://obd.hcraontario.ca/)
   for a licensed new-home builder or the [Toronto licence lookup](https://secure.toronto.ca/LicenceStatus/search.do)
   for a licensed business. The [WSIB clearance lookup](https://clearances.wsib.ca/Clearances/eclearance/start?lang=en)
   can help verify an Ontario business's legal/trade name when a real CRA BN
   is available. Refer to the firm's own public main office or contact form.
   Treat a business identity match as a lead, not proof it holds the job.
4. For City projects, search the [Toronto Bids Portal](https://www.toronto.ca/business-economy/doing-business-with-the-city/searching-bidding-on-city-contracts/toronto-bids-portal/)
   by project address or name. Match the work and date before naming an
   awardee, and label general contractors according to the source. For a
   private project, related permit records and the project notice may be
   more useful than a web search for an unnamed subcontractor.
5. Ask directly who can authorize salvage and what is available. Nothing
   in the permit grants pickup permission or verifies materials. Do not
   add a private notes workflow at this time.

## How to continue

1. Inspect `git status`, `git log`, `origin/main`, the PR and the latest
   production run. Continue from the branch instead of replacing prior work.
2. Wire proven data into cards and filters first. Prefer a single optional
   records section for companion permits, heritage, dates and planning
   links. Keep cleared permits from looking like available leads. If
   storing multi-snapshot status changes later, store only permit history.
3. Add verified sources incrementally. For unsupported facts such as exact
   crew, pickup date or available quantity, use a contact route or leave
   the field absent. Link to archival imagery and public plans instead of
   republishing unsupported material, contractor or imagery claims.
4. Run the focused salvage tests, full isolated PostgreSQL suite, static JS
   checks and actionlint. For a local preview, set a temporary
   `DW_DATA_DIR`, run `salvage-refresh`, then `export --output` to a new
   directory with the same `DW_DATA_DIR`. Test on desktop and phone.
5. Push checkpoints, then use a focused PR and the existing production
   workflow. Verify the live page, CSS/JS, status payload and salvage RSS
   before declaring the feature live. Check the extra scheduled path when
   it has actually run.
