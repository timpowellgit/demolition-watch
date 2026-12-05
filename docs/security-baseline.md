# Security baseline

A review checklist for code and production. It is not a certification and it
does not describe a completed penetration test. Patterns adapted from the
author's `common-record` project, applied where they fit this stack.

## Current controls

- **Two database roles.** Migrations run as the schema owner (`DATABASE_URL`).
  Ingestion and the web application run as `demolition_watch_app`
  (`APP_DATABASE_URL`), which has `select`, `insert`, `update` and `delete` on
  tables but no `create` on the schema. A compromised ingestion path cannot
  alter the schema. Verified by `tests/test_security.py`.
- **Append-only provenance.** `source_snapshot` and `ingestion_error` reject
  `update` and `delete` via trigger. A download's checksum and a row-level
  failure, once recorded, cannot be rewritten.
- **Checksummed snapshots.** Each download is stored with its SHA-256; identical
  content is stored once. Raw data is therefore verifiable, not just present.
- **No access-control bypass.** Only unauthenticated open-data endpoints are
  fetched. The AIC document API (reCAPTCHA), `secure.toronto.ca` (403) and the
  robots-disallowed `legdocs` committee paths are never fetched. See AGENTS.md.
- **Identified automation.** Every request carries a `DemolitionWatch` user
  agent with a contact address; requests are rate-limited to one per second.
- **Secrets stay out of git.** `.env` is ignored and `.env.example` holds
  placeholders only. The local dev password in `docker-compose.yml` is a
  throwaway for a container bound to localhost.
- **CI.** Tests run against a real PostgreSQL service, including the
  privilege-boundary and append-only tests. Dependabot tracks Python and
  GitHub Actions dependencies weekly.

## Not yet built — required before launch

- Administrative authentication, session handling, CSRF protection and rate
  limiting (Milestone 5).
- Security headers and a content security policy on the public site
  (Milestone 4).
- Backups plus a restore that has actually been performed, not just configured
  (Milestone 8).
- Uptime and ingestion-failure alerting (Milestone 8).
- Rotation of the throwaway local database password.

## Rules for the administrative interface

When Milestone 5 is built, these are not optional:

- Authentication fails closed. A missing, malformed, expired or
  wrong-audience credential is treated as unauthenticated.
- Every write requires an exact same-origin `Origin` (or `Referer` fallback), an
  `application/json` body, and a body size limit. Missing origin fails closed.
- Administrative responses set `Cache-Control: no-store`.
- The reviewer's identity is stored with every decision, and decisions are
  append-only. Correcting a decision appends a new one.
- Nothing reaches Level 3 without a stored review record naming the reviewer,
  the document URL, the retrieval time and the extracted values.
- Subscriber email addresses live in their own table and are never joined by a
  public query.

## Secrets handling

- No credential, token or connection string in git, an issue, a pull request or
  chat.
- Production credentials belong in a password manager; only references
  (`op://...`) or platform secret stores hold them. Follow `common-record`'s
  `scripts/with-1password.sh` pattern if 1Password is used: refuse an implicit
  default account, refuse inherited automation tokens for local runs, and never
  print resolved values.
- Environment variables are the only channel into the process; `.env` is a
  local convenience, never a deployment mechanism.
