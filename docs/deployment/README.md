# Deployment

## Environments

|               | development                         | staging                                                | production                                        |
| ------------- | ----------------------------------- | ------------------------------------------------------ | ------------------------------------------------- |
| Compose files | `docker-compose.yml`                | base + `infrastructure/deploy/docker-compose.prod.yml` | same as staging                                   |
| Env file      | `.env` from `.env.example`          | from `infrastructure/deploy/production.env.example`    | same, values from the secret manager              |
| `APP_ENV`     | development                         | staging                                                | production (startup refuses development defaults) |
| TLS           | none (ports 8080–8082)              | Nginx 443 with real or internal certificates           | Nginx 443, HSTS, HTTP → HTTPS redirect            |
| Integrations  | console SMS/e-mail, sandbox payment | sandbox allowed; real test accounts preferred          | real SMS, SMTP, S3, PSP (`http`) or `disabled`    |

`APP_ENV=production` refuses to start with: dev or placeholder JWT/OTP secrets, the built-in
credential key, console SMS, the sandbox payment gateway, non-https PSP URLs, sandbox supplier
adapters, or local file storage (`apps/api/app/core/config.py`).

## Services

`postgres`, `redis`, `migrate` (one-shot `alembic upgrade head` as the schema owner), `api`
(FastAPI, runtime role under FORCE RLS), `scheduler` (periodic jobs, see
docs/integrations/README.md §9), `web`, `agency-dashboard`, `admin-dashboard` (Next.js
standalone), `nginx`, optional `prometheus` (`--profile monitoring`). The API is not published;
Nginx exposes the three apps on their own origins and only the payment return URL and the
gateway pages of the API.

## First deployment (staging or production)

1. DNS: three names (public site, agency panel, admin panel) pointing to the server.
2. Certificates in `$TLS_CERT_DIR/<domain>/fullchain.pem` and `privkey.pem` (e.g. certbot with
   the webroot `$ACME_WEBROOT`, which Nginx serves on port 80).
3. Env file: copy `infrastructure/deploy/production.env.example` to
   `/etc/travelnet/travelnet.env` (mode 600) and fill every value from the secret manager.
   Generate secrets with `openssl rand -hex 32` / `openssl rand -base64 32`.
4. Start:

   ```bash
   export TRAVELNET_ENV_FILE=/etc/travelnet/travelnet.env
   C="docker compose --env-file $TRAVELNET_ENV_FILE -f docker-compose.yml -f infrastructure/deploy/docker-compose.prod.yml"
   $C build && $C up -d
   $C exec api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').read())"
   ```

5. First admin: `$C exec api python -m app.cli create-platform-admin --mobile 09…`, then enrol
   TOTP MFA from the admin panel.
6. Admin → یکپارچه‌سازی‌ها: run the SMS, e-mail and gateway tests with the real accounts.
7. Schedule backups (below) and run one restore drill before opening to users.

CI boots exactly this overlay as staging with self-signed certificates on every push (TLS,
HSTS, redirect, payment return route, scheduler, writable e-invoice volume).

## Upgrades and rollback

1. Take a backup (`scripts/backup.sh`).
2. `git pull` the release tag, `$C build`, `$C up -d`. `migrate` runs before the API starts.
3. Probe `/readyz`, log in to each panel, check Admin → یکپارچه‌سازی‌ها.
4. Rollback: redeploy the previous tag. If the release had a migration, first
   `$C run --rm migrate alembic downgrade <previous revision>` (every migration has a tested
   downgrade; CI runs base → head → base → head). A downgrade that would drop data written
   since the upgrade must be replaced by a restore of the pre-upgrade backup, with approval.

## Backup and restore

- Backup (encrypted, checksummed; uses the read-only `travelnet_backup` role that bypasses RLS):

  ```bash
  DATABASE_DSN=postgresql://travelnet_backup:…@host/travelnet BACKUP_KEY_FILE=/secure/backup.key \
    scripts/backup.sh /backups
  ```

  Run it from cron at least daily, copy the files off the server, keep the key in the secret
  manager (never next to the backups).

- Restore into an **empty** database only:

  ```bash
  createdb -O travelnet_owner travelnet_restore
  TARGET_DSN=postgresql://travelnet_owner:…@host/travelnet_restore BACKUP_KEY_FILE=… \
    scripts/restore.sh /backups/travelnet-<ts>.dump.enc
  SOURCE_DSN=postgresql://travelnet_backup:…@host/travelnet \
  TARGET_DSN=postgresql://travelnet_backup:…@host/travelnet_restore scripts/verify-restore.sh
  ```

  `verify-restore.sh` checks the Alembic revision, the row count of every table, that the
  ledger balances and that RLS is still forced. Drill result (2026-12-10, dev data): restore in
  ~1 s, 60 tables identical, ledger balanced, RLS forced; the runtime role sees only what RLS
  allows on the restored copy.

- Uploaded documents live in the S3 bucket: enable bucket versioning / replication at the
  storage provider. E-invoice exports live in the `einvoices` volume until the accountant has
  them.

## Key rotation

- `JWT_SECRET`: rotating logs everyone out (all access tokens become invalid; refresh works).
- `OTP_PEPPER`: rotate at a quiet time; codes in flight (2 minutes) fail.
- `CREDENTIALS_KEK`: encrypted supplier credentials are bound to `CREDENTIALS_KEK_ID`; rotation
  needs a re-encryption job (not yet automated, see known limitations). Until then keep the
  key stable and backed up.
- Database role passwords: `ALTER ROLE … PASSWORD …`, update the env file, `$C up -d`.

## Monitoring and logs

- Logs: JSON on stdout (`docker compose logs`), with request ids; passwords, codes and tokens
  are redacted.
- Metrics: `/metrics` (Prometheus format) on the internal network; `prometheus` profile scrapes
  it.
- Errors: set `SENTRY_DSN` (any Sentry-compatible service). No personal data is sent;
  `SENTRY_TRACES_SAMPLE_RATE` (default 0) enables request tracing.
- Health: `/healthz` (process), `/readyz` (database and Redis). Each container has a
  healthcheck.

## Incident checklist

1. Payment complaints: Admin → مالی lists payments with gateway reference and tracking code;
   a payment is credited only after server-side verify, so "paid at the bank but pending here"
   is resolved by the PSP's reconciliation report and a manual record, never by editing rows.
2. SMS not arriving: Admin → یکپارچه‌سازی‌ها shows the outbox counts; check `last_error` in
   `notification_deliveries` and the provider panel.
3. Suspected account compromise: Admin → کاربران → suspend (revokes all sessions at once).
4. Data issue: never edit the ledger; corrections are reversal entries through the finance
   desk.

## Building behind a TLS-intercepting proxy

Both Dockerfiles accept an optional build secret: `docker build --secret id=extra_ca,src=ca.crt
--build-arg HTTPS_PROXY=… --network host …`.
