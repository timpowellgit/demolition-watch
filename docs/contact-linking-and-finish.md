# Contact linking: method, schema and finish criteria

Companion to [salvage-contact-continuation.md](salvage-contact-continuation.md).
That document says what to do; this one says how to decide, what to record, and
what "done" means. Written for the next agent picking this up cold.

## 0. Current state (verified 2026-12-05, 17:5x UTC)

| Fact | Value |
| --- | --- |
| `origin/main` | `b73b627` — salvage pages, contact filter, project contacts |
| Live deployment | built from `405d76d`, **before** salvage merged |
| Latest successful publish | run `47492064828`, 07:03 UTC |
| Running now | `47547665227` (`a0dbe48`), full refresh, in progress |
| Queued behind it | `47549825069` (`b73b627`), the salvage release |
| `/salvage`, `/salvage-feed.xml` | 404 — expected, see below |

**The 404s are not a bug.** The workflow's concurrency group `free-public-release`
does not cancel in progress (`cancel-in-progress: false`), so the salvage run
waits for the refresh that started earlier. The deployed asset tree is simply
the pre-salvage one. `public/status.json` confirms it: it has no `salvage_as_of`
or `salvage_source_version`, which only the salvage export writes.

Do not redeploy to "fix" the 404. Confirm the queue instead:

```sh
repo=timpowellgit/demolition-watch
gh run list --repo "$repo" --workflow publish-free.yml --limit 5 \
  --json databaseId,headSha,status,conclusion,createdAt,event
gh run watch 47549825069 --repo "$repo" --exit-status --interval 30
```

Success looks like: that run completes, then

```sh
site=https://demolition-watch.common-record.workers.dev
curl -fsS "$site/public/status.json" | jq '{salvage_as_of,salvage_source_version}'
curl -fsS -o /dev/null -w '%{http_code}\n' "$site/salvage"          # 200
curl -fsS "$site/salvage-feed.xml" | head -c 120                     # <rss ...>
```

If the queued run fails, read `gh run view <id> --log-failed` and fix the first
failing step before dispatching again. If it never starts because the refresh
is wedged, `gh run cancel 47547665227` is the lever — but cancelling the full
refresh means the day's data is not refreshed, so prefer waiting.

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

Only L3 and L4 are publishable as contacts. L2 alone is a lead, not a route.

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
| `verified_office` | L3, role explicitly stated |
| `notice_only` | L1 |
| `none` | L0 |

Also record: distinct reachable businesses, median minutes per project, and a
false-match log (address range, direction, stale record, wrong phase, shared
consultant). The baseline to beat is three offices across 11 permit/address
pairs, and zero confirmed demolition contractors.

**Success threshold for automating anything:** at least ten verified L3/L4
routes, with at least three found by the same repeatable source. Below that,
keep it manual.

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

**Manual only:** business registries, general search engines, permit-status
pages, council agenda attachments, tribunal decisions. **Never** bypass an
access control or scrape a gated source — see `AGENTS.md`.

## 5. Automation candidate (one, after the pilot)

The Lobbyist Registry bulk download is the only source that plausibly supports
candidate generation without scraping. Prototype it locally:

- normalise the address in the registry's subject/beneficiary fields;
- match only exact numbers, or ranges whose parcels are confirmed elsewhere;
- treat a match as a **candidate**, never as evidence;
- keep natural-person records and raw registry text out of the repo and the
  published export.

Only add a tool if §3's threshold is met. A candidate generator that produces
leads nobody verifies is worse than the manual queue.

## 6. Publishing

- Add verified rows to `demolition_watch/salvage_project_contacts.json` using
  the fields already rendered by `demolition_watch/web/templates/salvage.html`
  (`project`, `role`, `business`, `phone`, `email`, `website`, `evidence`,
  `address_evidence`, `evidence_label`, `evidence_date`, `verified`, `permits`).
- `salvage.attach_project_contacts` exposes one `project_contact` per record.
  If a project gains a real demolition contractor, use the exact role
  `Demolition contractor`, keep the office referral in the research record, and
  make the contractor the primary contact. Do not emit two contacts on one card
  without migrating the template and the contact filter together.
- The template currently renders phone and email unconditionally. Make each
  link conditional and label a form link as a form before publishing a
  single-channel contact.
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
- [ ] Counts reported by project and by permit/address pair, against the
      11/387 baseline.
- [ ] False-match log written up.
- [ ] A recommendation: automate the lobbyist-registry candidate step, or keep
      the manual queue.

## 8. Open decisions for the human

1. **Two roles on one card** — contractor plus office referral — or one primary
   contact per project? The template and filter need changing together if both.
2. **Numbered companies** — publish the entity at L2 with no channel, or hide
   them until an L3 link exists?
3. **Permits-only dispatch** — if contact-only edits keep waiting behind the
   daily refresh, add a tested manual mode that regenerates the export without
   reimporting City sources.
