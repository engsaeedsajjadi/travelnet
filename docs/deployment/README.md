# Deployment

## Environments

|              | development        | staging                  | production                                      |
| ------------ | ------------------ | ------------------------ | ----------------------------------------------- |
| Compose file | docker-compose.yml | docker-compose.yml + env | orchestrator templates (TBD with hosting, B-08) |
| SMS          | console (logs OTP) | sandbox                  | real adapter required (startup refuses console) |
| Secrets      | .env               | secret manager           | secret manager                                  |
| TLS          | none               | Nginx with certs         | Nginx/LB with certs + HSTS                      |

## Environment variables

See `.env.example` and `apps/api/app/core/config.py`. Required outside development:
`JWT_SECRET`, `OTP_PEPPER` (≥ 32 random chars, never placeholders), `DATABASE_URL` (runtime role),
`MIGRATION_DATABASE_URL` (owner role), `REDIS_URL`, `CORS_ORIGINS`, `SMS_PROVIDER`.
Next.js apps: `API_INTERNAL_URL`, `APP_PUBLIC_ORIGIN` (public origin used by the CSRF check).

## Procedure

1. Provision Postgres roles (`infrastructure/docker/postgres/init/01-roles.sh` shows the shape; use vault-generated passwords).
2. `docker compose run --rm migrate` (runs `alembic upgrade head` as owner).
3. Start api, apps, nginx. Probe `/readyz` (DB + Redis) on the internal network.
4. Create first admin: `python -m app.cli create-platform-admin --mobile …`; enrol MFA.

## Building behind a TLS-intercepting proxy

Both Dockerfiles accept an optional build secret: `docker build --secret id=extra_ca,src=ca.crt
--build-arg HTTPS_PROXY=… --network host …`.

## Backup and restore

- Backup: `DATABASE_DSN=postgresql://travelnet_backup:…@host/travelnet BACKUP_KEY_FILE=… scripts/backup.sh /backups`
- Restore (into an empty database only): `TARGET_DSN=… BACKUP_KEY_FILE=… scripts/restore.sh file.dump.enc`
- Keep the key file in the secret manager, not with the backups. Run a restore drill monthly.
