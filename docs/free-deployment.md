# Free public release

The first release publishes automatic application flags, address search, maps,
property pages, City approval statistics, sources and RSS. Manual review,
document upload and email subscriptions are Phase 2. Unverified flags remain
explicitly unverified. The existing review implementation remains available
locally but is not part of the hosted site.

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
SITE_URL=https://demolition-watch.<your-workers-subdomain>.workers.dev \
  .venv/bin/python -m demolition_watch export --output dist
```

The output directory must be empty. A failed export must never be deployed.
For a small local preview, use `--limit 10 --output /path/to/new-preview`.
A limited preview is labelled in `public/status.json`; do not deploy it.

The exporter checks the latest result of **every** source and refuses stale
or failed ingestion. It creates an allowlisted asset tree and never copies
`data/`, `.env`, upload directories or admin templates. It opens the database
read-only. Reviewable property content, public municipal descriptions and City
register counts remain public; private document binaries never leave the laptop.

## One-time account setup

1. Confirm the existing personal Cloudflare and Neon accounts are on free
   plans for these resources. Identify the Cloudflare `workers.dev` subdomain.
2. Create a separate Neon Free project for Demolition Watch. With its owner
   connection, create a non-owner `demolition_watch_app` login, revoke public
   schema creation, grant schema usage and default table/sequence privileges
   as in `docker/initdb/01-app-role.sh`. Run `python -m demolition_watch db init`
   **once as the owner** to apply the existing migrations. Keep the owner
   connection outside the daily workflow.
3. Use the new runtime connection for ingestion and export. Do not copy Common
   Record's database URI. Initial ingestion recreates the public dataset in
   the new project; the existing local database is not overwritten or uploaded.
4. Sign into Cloudflare locally with `npx wrangler login`, selecting the
   personal account. Build the full export with the correct `SITE_URL`, then
   deploy with `npx wrangler deploy`. `wrangler.jsonc` deploys static assets
   only; no Python process or Worker script is hosted.
5. Verify the actual public URL: search an address, open its property page,
   use map level/year/status filters, inspect the approval statistics and RSS,
   check `/public/status.json`, and confirm `/admin` and `/subscribe` return 404.

Prefer password-manager injection or secret-store entry over plaintext files.
Never paste tokens, passwords, or connection strings into chat or workflow logs.

## Daily publication

In GitHub create an environment named `free-production` with:

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `DW_RUNTIME_DATABASE_URL` | New project's least-privilege connection, with TLS |
| Secret | `CLOUDFLARE_API_TOKEN` | New deploy token scoped to this account's required Worker permissions |
| Variable | `CLOUDFLARE_ACCOUNT_ID` | Existing personal Cloudflare account ID |
| Variable | `SITE_URL` | Actual HTTPS origin of the new site |
| Variable | `DW_CONTACT` | Project contact address used in City requests |

Finally set the **repository variable** `FREE_RELEASE_ENABLED=true` and run
`Refresh and publish free public site` manually. The workflow never receives
schema-owner credentials. It serializes publications, ingests all sources,
assesses, exports, verifies free asset limits, deploys and checks that the live
snapshot matches the build. A failed refresh/export does not deploy over the
last good public release. Keep GitHub failed-workflow notifications enabled.

The scheduled run is at 05:23 UTC daily. GitHub schedules are best-effort and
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

## Phase 2

Bring back the existing document review, verified-proposal publication,
printable notices and optional subscriptions when their hosting, persistence
and operating process have been tested. None is a gate for the automatic
read-only first release. The VPS instructions are an optional later route,
not a requirement to launch.
