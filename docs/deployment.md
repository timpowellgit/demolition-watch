# Deployment

Status: **not deployed.** Everything below is implemented and tested locally.
Deploying needs a host, a domain and mail credentials, which are decisions for
the project owner, not something code can supply.

## What the application needs

| Requirement | Why |
| --- | --- |
| A Linux host with Docker and Docker Compose | Runs the web container and PostgreSQL |
| A domain name | Canonical links, sitemap, email links, `SITE_URL` |
| HTTPS termination | Session cookies are `Secure` when `SITE_URL` starts with `https://` |
| SMTP credentials | Subscription confirmation and alerts; without them mail is spooled to disk |
| An operator password hash | `python -m demolition_watch admin-password` (colon-separated, safe in `.env`) |
| A backup destination | Encrypted, off the database host |

## First deployment

1. On the host, clone the repository and create `.env`:

   ```bash
   POSTGRES_PASSWORD=<long random>
   DW_APP_PASSWORD=<long random>
   DW_SECRET_KEY=<long random>
   DW_ADMIN_EMAIL=you@example.com
   DW_ADMIN_PASSWORD_HASH='pbkdf2_sha256:<iterations>:<salt>:<hash>'
   SITE_URL=https://your.domain
   DW_SMTP_HOST=smtp.example.com
   DW_SMTP_PORT=587
   DW_SMTP_USER=...
   DW_SMTP_PASSWORD=...
   DW_MAIL_FROM='Demolition Watch <alerts@your.domain>'
   DW_CONTACT=you@example.com
   ```

2. Start the stack:

   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   docker compose -f docker-compose.prod.yml exec web \
     python -m demolition_watch ingest --refresh
   docker compose -f docker-compose.prod.yml exec web \
     python -m demolition_watch assess
   ```

3. Check `https://your.domain/healthz` returns `{"ok": true, "database": "up"}`.

## Daily jobs

Both are idempotent and safe to re-run.

```bash
# 04:15 UTC: fetch, load, detect changes, re-assess, notify
python -m demolition_watch ingest --refresh
python -m demolition_watch assess
python -m demolition_watch notify
```

Run them from cron on the host, or a scheduled job that execs into the web
container. If ingestion fails, `ingestion_run` records the failure and
`stats` shows it; wire an alert to that query or to a non-200 `/healthz`.

## Backup and restore

A backup is not real until it has been restored once. Do both.

With Compose, the database container already has `pg_dump`:

```bash
# Nightly
docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U demolition_watch -Fc demolition_watch > /backups/dw-$(date -u +%Y%m%d).dump
docker compose -f docker-compose.prod.yml exec -T db \
  pg_restore --list < /backups/dw-$(date -u +%Y%m%d).dump > /dev/null
```

On a host with PostgreSQL client tools, `scripts/backup_database.sh` does the
same thing and prunes archives older than 30 days:

```bash
DATABASE_URL=postgresql://owner:...@host:5432/demolition_watch \
  scripts/backup_database.sh /backups
```

Restore drill, on a disposable database, never production:

```bash
createdb demolition_watch_restore
pg_restore --no-owner --dbname demolition_watch_restore /backups/<file>.dump
psql demolition_watch_restore -c 'select count(*) from property'
dropdb demolition_watch_restore
```

Record the date of the last successful drill. The archive contains subscriber
email addresses; encrypt it and restrict access.

## What is deliberately absent

- No Kubernetes, message broker or microservice. One container, one database.
- No CDN or external font. MapLibre is vendored; only map tiles are remote.
- No third-party auth service. One operator, one hashed password, signed cookie.
- No automatic deploy from `main`. Deployment is a deliberate command.
