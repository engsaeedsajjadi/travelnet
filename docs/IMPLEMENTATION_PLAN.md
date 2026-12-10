# TravelNet Implementation Plan

Status of each item lives in [PROGRESS.md](PROGRESS.md). Architecture decisions live in
[DECISIONS.md](DECISIONS.md). External blockers live in [BLOCKERS.md](BLOCKERS.md).

## Phase 0 inspection result (2026-12-10)

- The repository was empty: no existing code, configuration or documentation to preserve.
- Toolchain available in the build environment: Node 22, pnpm 10, Python 3.13, uv,
  PostgreSQL 16, Redis 7, Docker 29.
- No supplier, payment gateway or SMS credentials exist. All such integrations are built
  behind adapter interfaces with clearly labeled sandbox implementations (see BLOCKERS.md).

## Architecture summary

```
travelnet/
  apps/api                FastAPI (Python 3.13), SQLAlchemy 2, Alembic, Celery
  apps/web                Public B2C site (Next.js App Router, fa-IR, RTL)
  apps/agency-dashboard   Agency (tenant) dashboard (Next.js)
  apps/admin-dashboard    Platform operator console (Next.js)
  packages/ui             Design tokens, Tailwind preset, shared React components
  packages/contracts      Typed API client + types generated from the OpenAPI spec
  packages/shared         Locale utilities: Persian digits, Jalali dates, money (IRR/IRT), mobile validation
  infrastructure/         Dockerfiles, Nginx, Prometheus config
```

Backend layering per domain module (`app/modules/<domain>/`):
`models.py` (SQLAlchemy) → `schemas.py` (Pydantic v2) → `service.py` (business rules,
transactions) → `router.py` (HTTP, auth dependencies). Cross-cutting code lives in
`app/core/` (config, db, security, errors, logging, tenancy, idempotency, audit).

## Phases and deliverables

| Phase | Scope                                                                                                                                                                                           | Exit criteria                                                                                                |
| ----- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| 0     | Inspection, plan, decisions, blockers                                                                                                                                                           | Docs exist                                                                                                   |
| 1     | Monorepo, 3 Next.js apps, FastAPI, Postgres, Redis, Docker Compose, lint/format, tests, CI                                                                                                      | `make check` green; `docker compose up` serves all apps; health checks pass                                  |
| 2     | Users, OTP + password auth, sessions with refresh rotation, RBAC, agencies, branches, membership-derived tenant context, RLS, audit log, security tests                                         | Cross-tenant / IDOR / privilege-escalation tests pass against real Postgres with RLS                         |
| 3     | Suppliers, contracts, capabilities, provider connections, travel_products + 6 service-specific detail tables, inventory (+history), pricing rules, catalog APIs                                 | Product publish → inventory → price flows tested                                                             |
| 4     | Agency/supplier discovery, partnerships, RFQ, offers, counteroffers (negotiations), acceptance                                                                                                  | RFQ → offer → counter → accept tested, tenant-scoped                                                         |
| 5     | Booking state machine, items, passengers, events, documents, idempotency, provider adapter framework (registry, capabilities, retry, timeout, circuit breaker), sandbox providers, cancellation | Invalid transitions rejected; duplicate booking prevented; concurrent inventory holds safe                   |
| 6     | Accounts, double-entry ledger (immutable, reversal-only), payments via gateway abstraction (sandbox), commissions, refunds, settlements, reconciliation, invoices                               | Ledger invariant tests (every entry balances, sum of all accounts = 0 per currency), duplicate-payment tests |
| 7     | Subscription plans/lifecycle/invoices, CRM (customers, contacts, notes, assignments), support tickets, disputes + evidence                                                                      | Ownership policies tested                                                                                    |
| 8     | Public site, agency dashboard, admin dashboard wired to APIs; RTL, Jalali, dark/light                                                                                                           | Vitest component tests + Playwright E2E for core journeys                                                    |
| 9     | Payment / SMS / travel provider adapter interfaces finalised, sandbox adapters, production integration requirement docs                                                                         | Adapter contract tests pass                                                                                  |
| 10    | Full test run, security tests, load tests (search, concurrent booking), migration up/down tests, backup/restore drill, staging config, release docs                                             | Final report                                                                                                 |

## Working method per phase

1. Inspect existing files. 2. Implement. 3. `make lint`. 4. `make test`. 5. Fix.
2. Update docs + PROGRESS.md. 7. Record blockers. Commits are local only until the
   repository owner authorises a remote.

## Resume command

```
cd travelnet && make bootstrap && make check
# then continue with the first unchecked item in docs/PROGRESS.md
```
