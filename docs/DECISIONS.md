# Architecture Decision Records

Each entry: context, decision, consequences. Newest last.

## ADR-001 Monorepo with pnpm workspaces + a uv-managed Python app

- **Decision:** pnpm workspaces for `apps/web`, `apps/agency-dashboard`, `apps/admin-dashboard`
  and `packages/*`. `apps/api` is a standalone Python project managed by `uv` (lockfile
  committed). A root `Makefile` is the single entry point for lint/test/build.
- **Why:** one repo, shared TS packages without publishing, reproducible Python env.

## ADR-002 Synchronous SQLAlchemy 2 with psycopg 3

- **Decision:** FastAPI path operations are sync (`def`) and run in the threadpool; DB access
  uses SQLAlchemy 2 ORM with psycopg 3.
- **Why:** explicit transactions, `SELECT ... FOR UPDATE`, `SET LOCAL` for RLS context and
  Celery workers all share one simple model. Throughput is bounded by Postgres, not by the
  event loop. Can be revisited per-endpoint (e.g. WebSockets are async).

## ADR-003 Tenant isolation = application scoping + PostgreSQL RLS

- **Decision:** two database roles. `travelnet_owner` owns the schema and runs Alembic.
  `travelnet_app` is used by the API at runtime; it is not the table owner and has no
  `BYPASSRLS`, so RLS policies always apply. Each request transaction runs
  `SET LOCAL app.agency_id = '<uuid>'` and `SET LOCAL app.is_platform = 'on|off'`, resolved
  **only** from the authenticated user's verified membership (never from client input).
  Policies on tenant tables: `agency_id = current_setting('app.agency_id', true)::uuid OR
app.is_platform = 'on'`. Services additionally filter by agency explicitly (defence in depth).
- **Consequences:** a bug in a service query cannot leak another tenant's rows. Platform
  (admin) access to tenant data goes through an explicit, audited "platform scope".

## ADR-004 Authentication

- Mobile OTP (6 digits, hashed with HMAC-SHA256 + server pepper, 2-minute TTL, max 5 attempts,
  per-mobile rate limits in Redis) and optional password (Argon2id).
- Access token: JWT (HS256 in dev; key from secret store), 15 min, contains `sub`, `sid`, `jti`.
- Refresh token: opaque 256-bit random, stored as SHA-256 hash in `user_sessions`, rotated on
  every use. Reuse of a rotated token revokes the whole session family (theft detection).
- TOTP MFA required for platform administrators.

## ADR-005 Money

- All amounts are `BIGINT` minor units with an explicit `currency` column (ISO 4217).
  IRR has no minor unit in practice, so `amount` for IRR is whole Rials. IRT (Toman = 10 IRR)
  is a **display-only** unit, never stored. Floating point is never used for money.

## ADR-006 IDs and time

- UUID primary keys (uuid4 generated in Python, `gen_random_uuid()` default in DB).
- All timestamps `timestamptz`, stored UTC. Display in Asia/Tehran with the Jalali (persian)
  calendar via `Intl` (`fa-IR-u-ca-persian`).

## ADR-007 API conventions

- Base `/api/v1`. Errors use one envelope: `{"error": {"code", "message", "details", "request_id"}}`.
- Every response carries `X-Request-ID`. Lists use `?page=&page_size=` and return
  `{"items", "total", "page", "page_size"}`.
- Mutating financial/booking endpoints require an `Idempotency-Key` header (Phase 5/6).

## ADR-008 Frontend stack

- Next.js App Router, React 19, TypeScript 5.9 (TS 7 native compiler not yet adopted by the
  Next toolchain), Tailwind CSS v4, shadcn-style components owned in `packages/ui`,
  Lucide icons, TanStack Query, React Hook Form + Zod.
- Font: Vazirmatn served locally from the `@fontsource/vazirmatn` package (no Google Fonts CDN).
- `<html lang="fa" dir="rtl">` by default.

## ADR-009 External integrations

- Payment gateways, SMS providers and travel suppliers are reached only through adapter
  interfaces with capability declarations. Only `sandbox`/`console` adapters ship. They are
  labeled as such in code, API responses (`provider.is_sandbox = true`) and UI. A sandbox
  adapter can never be enabled when `APP_ENV=production` (startup check).
