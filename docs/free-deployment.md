# Free public release

The static site publishes building files, Council comparisons, hearing notices,
permit matches, post-approval reports, address search, maps and RSS. Manual review,
document upload and email subscriptions are Phase 2. Unverified flags remain
explicitly unverified. The existing review implementation remains available
locally but is not part of the hosted site.

The public release is live at
[demolitionwatch.ca](https://demolitionwatch.ca).
Daily publication is enabled at 05:23 UTC. The full hosted refresh, assessment,
export, deployment and exact-build verification
[passed on 2026-12-05](https://github.com/timpowellgit/demolition-watch/actions/runs/47490653259)
in 1 minute 17 seconds, publishing 16,291 property pages. The live status file
confirmed all six source refreshes and `preview: false`. Future runs remain
subject to the free quotas and failure checks below.

## Architecture and budget

Daily GitHub Actions → existing Python ingestion/assessment → Neon Free
PostgreSQL → generated HTML/JSON → Cloudflare Workers Static Assets (Free).

There is no always-on application server, container, D1, Hyperdrive, paid
Worker invocation, SMTP provider or R2 subscription required. Visitors never
connect to Neon. Search and map filtering run in the browser against explicitly
selected public fields. No public export includes database dumps, private
documents, subscribers, credentials, or an operator endpoint.

The initial local database measured 201 MB on 2026-12-05. This fits Neon's
current 1 GB/project free storage allowance; daily compute must still be
measured against its 100 CU-hours/month allowance. Use a **separate free
project**, with a small autosuspending compute endpoint, in the existing
personal Neon account. Do not modify Common Record's project or credentials.

Cloudflare Free allows 20,000 assets and 25 MiB per file. The exporter refuses
to exceed those limits. Only addresses with applications or approval records
receive pages; it does not generate a page for every rental registry address.
Use the free `workers.dev` hostname initially; no domain purchase is needed.
Do not enable paid plans or automatic upgrades. If quotas become a constraint,
reduce the workload or request a decision; do not introduce a bill.

References (verified 2026-12-05):

- [Cloudflare static assets billing](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/)
- [Cloudflare limits](https://developers.cloudflare.com/workers/platform/limits/)
- [Neon Free](https://neon.com/pricing)
- [GitHub public repository runner billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

## Local export

Use the existing configured least-privilege `APP_DATABASE_URL`. No schema-owner
connection is needed to export. Supply the intended public origin in `SITE_URL`:

```bash
python -m scripts.fetch_briefs
python -m demolition_watch.web.progress
python -m demolition_watch.tracking
DW_BRIEFS=1 SITE_URL=https://demolitionwatch.ca python -m demolition_watch export --since 2023-01-01 --output dist
```

The workflows enable the building files with `DW_BRIEFS=1`. Both refresh feeds and fetch the public citation edition. The release reference and expected SHA-256 live in `demolition_watch/web/briefs.py`. For an offline replay, reuse those exact cached inputs and the same database snapshot. The calendar and 90-day windows depend on the Toronto date.

The editor creates a new edition by running `python -m scripts.prepare_briefs EVIDENCE REGISTER EDITORIAL GRADES OUTPUT` against separately maintained structured readings. REGISTER is the corresponding public decisions JSON. EDITORIAL contains individually sourced proposal, lead and correction summaries. GRADES is the comparison eligibility CSV. The script selects fields from the document readings, exact reviewed address lists, municipal address points, rent benchmark and historical index. It never reads private submissions. Inspect the output for sensitive material, conflicting decisions and newer amendments before publishing a new versioned release asset. Update the edition and digest together. Never replace an old edition in place.

A clean checkout can rebuild the public directory from the release asset. This reproduces the joins, comparison exclusions and display. It cannot reproduce the original human or AI reading of a document. Missing or changed register evidence suspends the comparison for that file. A permit date alone cannot establish construction or return. An address with no unique point remains visible in the list. Source outages appear in `public/status.json`. A failure fetching or verifying the citation edition blocks release.

A public reader can inspect [all cases](https://demolitionwatch.ca/public/cases.json), [comparison data](https://demolitionwatch.ca/public/comparisons.json) and [changes](https://demolitionwatch.ca/public/updates.json). Count distinct file IDs within a category. History entries can refer to an approval in the same file. Never sum both.

The output directory must be empty. A failed export must never be deployed.
For a small local preview, use `--limit 10 --output /path/to/new-preview`.
A limited preview is labelled in `public/status.json`; do not deploy it.

The exporter checks the latest result of **every** source and refuses stale
or failed ingestion. It creates an allowlisted asset tree and never copies
`data/`, `.env`, upload directories or admin templates. It opens the database
read-only. Reviewable property content, public municipal descriptions and City
register counts remain public; private document binaries never leave the laptop.

## Infrastructure and secrets as code

`wrangler.jsonc` is the source of truth for Cloudflare's Worker identity,
account, static assets, routing and compatibility settings. The exported
`_headers` file manages response policy. Deploy with Wrangler; do not configure
the service through browser automation. Do not introduce Terraform to manage
the same Worker alongside Wrangler.

`infra/free-production.json` records the separate Neon project, branch,
endpoint and GitHub environment. The personal accounts are shared with Common
Record, but project resources, state and credentials are separate. Neon uses
0.25 CU and its Free plan's default automatic suspension.

`scripts/setup_free_production.py` validates the exact project identity, stores
database credentials in personal 1Password, applies migrations separately,
creates the limited runtime role, and prepares the GitHub environment. With
`--seed-from-env` it preserves existing published property IDs by copying only
allowlisted public tables into an empty destination. It omits subscriber,
notification, private review and document tables. It refuses to seed over a
populated database. Local snapshot paths and failure traces are not copied.

```bash
.venv/bin/python scripts/setup_free_production.py \
  --op-account <personal-account-id> --contact <project-contact-email>
```

Only non-secret identifiers are committed. Runtime credentials are stored in
`DemolitionWatchDeploy/neon-runtime`; migration credentials are in
`DemolitionWatchInfra/neon-migrations`. The CI service account can read only
`DemolitionWatchDeploy`, cannot change items, and cannot read the migration
vault or its own bootstrap token. That bootstrap token is stored in the
personal-only `Personal/demolition-watch-github-service-account` item and copied
to GitHub's protected secret storage. Only the `main` branch can use the
production environment. No resolved `.env` is created.

Local commands select the personally owned account explicitly:

```bash
DW_OP_ACCOUNT=<personal-account-id> scripts/with-1password.sh runtime \
  .venv/bin/python -m demolition_watch stats
```

`config/onepassword.*.env` contains references only. The wrapper refuses an
implicit account or inherited service-account credentials. Database URIs
require TLS certificate and hostname verification. When binary libpq cannot
locate the OS CA bundle, supply the trusted bundle through `SSL_CERT_FILE`;
never disable certificate verification.

### Cloudflare credential bootstrap

The declared deploy policy is `infra/cloudflare-deploy-token.json`: Worker
script deployment in the existing personal account, no billing rights.
`scripts/provision_cloudflare_token.py` plans or applies that policy using the
Cloudflare API and stores the result directly in personal 1Password. It never
prints the token or puts it in a local file or Terraform state.

```bash
.venv/bin/python scripts/provision_cloudflare_token.py --op-account <personal-account-id>
DW_OP_ACCOUNT=<personal-account-id> scripts/with-1password.sh cloudflare-bootstrap \
  .venv/bin/python scripts/provision_cloudflare_token.py \
  --op-account <personal-account-id> --apply
```

The one-time parent credential belongs in
`DemolitionWatchInfra/cloudflare-token-bootstrap/credential`. It needs API
Tokens Write plus authority for the declared Worker permission. The limited
Wrangler OAuth login cannot mint API tokens; having a signed-in browser does
not supply an API bootstrap credential. Alternatively, an existing dedicated
deploy token can be placed directly in
`DemolitionWatchDeploy/cloudflare-worker-deploy/credential`.

The application and its settings are managed through code; initial account
authentication and supplying the bootstrap credential are operator actions.
No browser-controlled infrastructure changes are required.

The initial dedicated deployment token was created through the account UI as
an explicitly authorized one-time credential bootstrap and saved directly in
the personal deployment vault. Its only permission is Workers Scripts Edit
for the declared account. All service configuration and deployments use code.

### Initial public deployment

1. Confirm the existing personal Cloudflare and Neon accounts are on free
   plans for these resources. Identify the Cloudflare `workers.dev` subdomain.
2. Provision the separate Neon Free project and run the setup script above.
   Keep the owner connection outside the daily workflow.
3. Use the new runtime connection for ingestion and export. Do not copy Common
   Record's database URI. The initial seed copies only allowlisted public data
   to preserve already published address IDs. The local database is unchanged;
   no subscribers, private reviews or uploaded documents are transferred.
4. Inject the deployment token from personal 1Password and run
   `npx wrangler deploy`. The initial bootstrap deployment used the operator's
   limited Wrangler OAuth login, stored encrypted with its key in the OS
   keychain. `wrangler.jsonc` deploys static assets only; no Python process or
   application Worker script is hosted.
5. Verify the actual public URL: search an address, open its property page,
   use map level/year/status filters, inspect the approval statistics and RSS,
   check `/public/status.json`, and confirm `/admin` and `/subscribe` return 404.

Prefer password-manager injection or secret-store entry over plaintext files.
Never paste tokens, passwords, or connection strings into chat or workflow logs.

## Daily publication

The same job checks Toronto's active and cleared permits and the Mississauga,
Brampton, and Oakville feeds every four hours. It compares the resulting
public salvage records and date with the deployed snapshot. The extra checks
skip rental database ingestion and skip deployment when the snapshot is
already current. A failed permit feed leaves the last published site live.
The daily full job also refreshes the salvage snapshot and
joins recent demolition entries to municipal address points by their public
identifier and address. It fetches these records separately from the
multi-unit permits used by the rental detection engine. Run
`python -m demolition_watch salvage-refresh` before a local export to populate
the page. Only selected public fields and short labels derived from the work
description are exported. The builder field displays clearly identified
businesses only. The map links out to Street View with no API key. Saved
leads are stored in the user's browser.

In GitHub create an environment named `free-production` with:

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `OP_SERVICE_ACCOUNT_TOKEN` | Read-only access to the project's deployment vault only |
| Variable | `CLOUDFLARE_ACCOUNT_ID` | Existing personal Cloudflare account ID |
| Variable | `SITE_URL` | Actual HTTPS origin of the new site |
| Variable | `DW_CONTACT` | Project contact address used in City requests |

Finally set the **repository variable** `FREE_RELEASE_ENABLED=true` and run
`Refresh and publish free public site` manually. The workflow never receives
schema-owner credentials. It serializes publications, ingests all sources,
assesses, exports, verifies free asset limits, deploys and checks that the live
snapshot matches the build. A failed refresh/export does not deploy over the
last good public release. Keep GitHub failed-workflow notifications enabled.

Every run downloads the sources again. `--reuse-unchanged` avoids reprocessing
identical bytes only when the latest completed import succeeded without row
errors, the snapshot is still the newest committed version, and the loader and
schema fingerprint matches. Loader/schema edits force a full import. Omit that
flag to force reprocessing manually. The initial pre-fingerprint imports are
recognized only for their exact original loader/schema version; the copied
seed was checked to have zero ingestion errors. New seeds require a full import.
Property pages are fetched in batches of 500 so network round trips do not
grow with every individual page. A run has a three-hour ceiling for changed
datasets; measure actual compute use rather than treating that ceiling as the
expected duration.

The workflow loads the runtime database URI and Cloudflare deployment token
from personal 1Password at execution time. The scheduled run is at 05:23 UTC daily. GitHub schedules are best-effort and
can be delayed; public-repository schedules can be disabled after inactivity.
Check workflow notifications and the visible timestamp. The site warns in the
browser if the snapshot is older than 36 hours. This does not pretend to be a
live database health endpoint. Every source's refresh time is public at
`/public/status.json`.

Keep compressed raw snapshots outside git for provenance. Hosted workflow
downloads are temporary; the first release's daily job does not provide a
durable raw-snapshot archive or an independent database backup. The existing
local snapshots and database should be retained. Durable offsite provenance
storage and recovery automation need a separate free-quota implementation
before relying exclusively on hosted history.

## Review against the same database

The review interface is already implemented and stays in the repository. It does
not need to be public, and it does not need a paid server: run it where you are,
against the same database the exporter reads.

```bash
APP_DATABASE_URL='postgresql://...' \
DW_ADMIN_EMAIL='you@example.com' \
DW_ADMIN_PASSWORD_HASH='pbkdf2_sha256:...' \
  python -m demolition_watch serve --port 8000
```

Open `http://127.0.0.1:8000/admin`. Nothing is exposed to the internet, so no
tunnel and no Access application are required. A verified Level 3 review appears
on the public site at the next publication: run **Refresh and publish free
public site** manually, or export and deploy locally.

Two rules:

- Review writes and the daily workflow must use the same database. Never
  publish from a second copy, or a published review will disappear at the next
  refresh.
- The exporter reads the current schema. Apply migrations before deploying code
  that depends on them.

## Migrations

The publish workflow deliberately never holds schema-owner credentials. Apply
schema changes with the manual **Apply database migrations (free project)**
workflow, which uses the `free-production` environment and the
`DW_OWNER_DATABASE_URL` secret. That workflow is the only place owner
credentials are used.

## Backup warning

Neon Free keeps a short point-in-time window (six hours on the existing
Common Record project) and there is no offsite copy yet. A bad migration or an
accidental delete can therefore lose review history permanently. Until a real
backup exists, take a dump before every migration:

```bash
pg_dump --format=custom --no-owner "$DW_OWNER_DATABASE_URL" > before-migration.dump
```

The public pages can be regenerated from the City's data. Review decisions,
uploaded evidence and their provenance cannot.

## Phase 2

Email subscriptions remain off. The review, verified-propagation, printable
notice and newsletter features exist in the application; only the parts that
need a sending provider or a public admin surface are deferred. A VPS is an
optional route for an always-on review interface, not a requirement for the
public site or for reviewing locally.
