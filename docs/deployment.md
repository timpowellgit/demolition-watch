# Deployment

**For the first public release use [free deployment](free-deployment.md).**
Manual review and subscriptions are Phase 2. The VPS architecture below is an
optional later deployment; purchasing a server is not a launch requirement.

Optional VPS stack status: **prepared locally, not deployed.** This alternative
needs a VPS, a domain and a Cloudflare tunnel. The public static release is
already deployed through the separate free architecture linked above.

## Shape

```
Internet → Cloudflare (Access on /admin) → cloudflared → web:8000 (loopback)
                                                             │
                                                         db:5432 (no host port)
```

Three services plus a one-shot migration task. No published database port, no
public application port; the app listens on `127.0.0.1:8000` so the tunnel is
the only way in.

## What the server needs

| Item | Notes |
|---|---|
| Linux VPS | 2 vCPU / 2 GB / 40 GB, Docker + Compose |
| Domain on Cloudflare | Registrar or any registrar with Cloudflare DNS |
| Tunnel token | Zero Trust → Tunnels → create → copy the token |
| Access application | Self-hosted app for `<domain>/admin*`, one-time PIN to your email |
| Backup destination | S3/R2 bucket; `age` recipient for encryption |

No SMTP is required for this release: email is disabled and the site says so.

## First deployment

1. Copy `.env.production.example` to `.env` and fill it:

   ```bash
   POSTGRES_PASSWORD=$(openssl rand -hex 24)
   DW_APP_PASSWORD=$(openssl rand -hex 24)
   DW_SECRET_KEY=$(openssl rand -base64 48)
   DW_ADMIN_PASSWORD_HASH=$(python -m demolition_watch admin-password)
   SITE_URL=https://watch.example.com
   DW_CONTACT=you@example.com
   CLOUDFLARE_TUNNEL_TOKEN=...
   AGE_RECIPIENT=age1...
   RCLONE_REMOTE=r2:demolition-watch-backups
   ```

2. Start the database and apply migrations. Migrations run once, as the owner,
   in a separate container that exits:

   ```bash
   docker compose -f docker-compose.prod.yml up -d db
   docker compose -f docker-compose.prod.yml run --rm migrate
   ```

3. Start the application and the tunnel:

   ```bash
   docker compose -f docker-compose.prod.yml up -d web
   docker compose -f docker-compose.prod.yml --profile tunnel up -d tunnel
   ```

4. Load data:

   ```bash
   docker compose -f docker-compose.prod.yml exec web python -m demolition_watch ingest --refresh
   docker compose -f docker-compose.prod.yml exec web python -m demolition_watch assess
   ```

5. Verify:

   ```bash
   curl -s https://watch.example.com/healthz
   curl -s https://watch.example.com/readyz   # 503 until the first ingest succeeds
   ```

## Configuration is validated at startup

`serve` refuses to start in production when:

- `SITE_URL` is not https;
- `DW_SECRET_KEY` is missing, a known default, or shorter than 32 characters;
- `APP_DATABASE_URL` is missing or equals the owner URL;
- `DW_ADMIN_PASSWORD_HASH` is missing, or a plaintext `DW_ADMIN_PASSWORD` is set;
- `DW_ADMIN_EMAIL` or `DW_CONTACT` is a placeholder;
- email is enabled without a host or a real sender.

Run the same check without starting anything:

```bash
docker compose -f docker-compose.prod.yml exec web python -m demolition_watch check
```

The web container is given `APP_DATABASE_URL` only. `DATABASE_URL` is set to an
empty string there, so migration credentials cannot leak into the serving
process.

## Daily job

```cron
15 4 * * * /opt/demolition-watch/scripts/daily_job.sh >> /var/log/demolition-watch.log 2>&1
```

`scripts/daily_job.sh` takes a lock (exit 75 if a run is already active),
retries ingestion three times with backoff, runs assessment only after a
successful ingest, then the (currently disabled) notification step, then fails
the job if the data is older than 36 hours. A failed ingest never reaches the
notification step.

Point an external uptime monitor at `/readyz`. It returns 503 when the database
is down or the last successful ingestion is older than 36 hours, so a dead
server or a dead cron job both produce an alert from outside.

## Backups

```cron
30 3 * * * DATABASE_URL=... AGE_RECIPIENT=... RCLONE_REMOTE=r2:... \
  /opt/demolition-watch/scripts/backup_database.sh /var/backups/demolition-watch
```

The script dumps the database in custom format, verifies the archive with
`pg_restore --list`, archives `data/documents` and `data/snapshots`, encrypts
everything with `age` before any upload, copies to the rclone remote, verifies
the remote copy, and prunes local files older than 30 days. It refuses to
upload unencrypted archives.

Restore drill — create an empty database first, then:

```bash
scripts/restore_drill.sh /var/backups/.../demolition-watch-<stamp>.dump.age \
  postgresql://.../demolition_watch_drill
```

The script restores and prints row counts; it never creates or drops a
database. Drop the scratch database yourself when satisfied. **Record the date
of the last successful drill.** An untested backup is a hope.

## Access and headers

- Cloudflare Access guards `/admin*` at the edge. The application keeps its own
  signed session, CSRF token and login throttling underneath.
- Responses carry CSP, `nosniff`, `frame-ancestors 'none'`, a referrer policy
  and HSTS when `SITE_URL` is https.
- `/admin*`, `/subscribe*`, `/unsubscribe` and `/healthz` are `no-store`.
- Static assets are cached for an hour. Nothing else is cached yet.

## What is not in this release

Email and subscriptions (disabled), Cloudflare Containers, D1, a frontend
rewrite, automatic deployment, and any caching beyond static assets.
