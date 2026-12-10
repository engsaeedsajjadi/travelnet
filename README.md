# TravelNet (تراول‌نت)

National hybrid travel marketplace and travel-agency network for Iran (B2B + B2C).

> Status: **Phase 2 of 10 complete** — foundation, identity, multi-tenant agencies with
> PostgreSQL RLS, three web apps and Docker deployment. See [docs/PROGRESS.md](docs/PROGRESS.md).
> No real supplier, payment or SMS integration is connected; see [docs/BLOCKERS.md](docs/BLOCKERS.md).

## Repository layout

| Path                    | What                                                                              |
| ----------------------- | --------------------------------------------------------------------------------- |
| `apps/api`              | FastAPI + SQLAlchemy 2 + Alembic (Python 3.13, uv)                                |
| `apps/web`              | Public site (Next.js App Router, fa-IR RTL) — port 3000                           |
| `apps/agency-dashboard` | Agency panel — port 3001                                                          |
| `apps/admin-dashboard`  | Platform operator console (TOTP MFA required) — port 3002                         |
| `packages/ui`           | Design tokens (Tailwind v4), components, Jalali date picker, app shell            |
| `packages/contracts`    | OpenAPI spec, generated TS types, typed client, BFF route handlers                |
| `packages/shared`       | Persian digits, Jalali dates, IRR/IRT money, Iranian mobile validation            |
| `infrastructure`        | Dockerfiles, Postgres role bootstrap, Nginx, Prometheus                           |
| `docs`                  | Plan, progress, decisions, blockers, architecture, database, security, deployment |

## Quick start (Docker)

```bash
cp .env.example .env
# set JWT_SECRET and OTP_PEPPER: openssl rand -hex 32
# set CREDENTIALS_KEK: openssl rand -base64 32
docker compose up --build
```

- Public site: http://localhost:8080 · Agency panel: http://localhost:8081 · Admin: http://localhost:8082
- OTP codes are **not sent** (no SMS provider). In development they are written to the API log:
  `docker compose logs api | grep dev_otp_code_for_local_testing`
- First platform admin:
  `docker compose exec api python -m app.cli create-platform-admin --mobile 0912XXXXXXX`
  then log in at :8082 and enrol TOTP MFA when prompted.

## Local development

Requires Node 22 + pnpm 10, Python 3.12+ + uv, PostgreSQL 16, Redis 7.

```bash
make bootstrap          # pnpm install + uv sync
make db-roles           # local Postgres roles + databases (or: make services)
make migrate
make api                # http://localhost:8000/docs
pnpm dev                # all three Next.js apps
make check              # lint + typecheck + tests + build
```

API tests run against a real PostgreSQL (`travelnet_test`) and Redis (db 15), because RLS and
tenant isolation cannot be tested with mocks.
