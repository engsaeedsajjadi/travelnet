# Progress

Last updated: 2026-12-10. Legend: [x] done and verified · [~] partial · [ ] not started.

## Phase 0 — Inspection and planning [x]

- [x] Repository inspected (empty; nothing to preserve)
- [x] IMPLEMENTATION_PLAN.md, PROGRESS.md, DECISIONS.md, BLOCKERS.md

## Phase 1 — Foundation [x]

- [x] pnpm monorepo (3 Next.js apps, 3 packages) + uv-managed FastAPI app
- [x] PostgreSQL (owner / runtime / backup roles), Redis
- [x] Structured JSON logging with secret redaction, request IDs, security headers, Prometheus `/metrics`, `/healthz`, `/readyz`
- [x] Error envelope, pagination, OpenAPI at `/api/v1/openapi.json`, generated TS types
- [x] Lint/format: ruff, mypy --strict, ESLint (next core-web-vitals + TS), Prettier
- [x] Tests: pytest (real Postgres + Redis), Vitest, Playwright
- [x] Docker: API + Next standalone images, Compose (postgres, redis, migrate, api, 3 apps, nginx, prometheus profile) — built and booted, login + agency registration verified through Nginx
- [x] CI workflow (`.github/workflows/ci.yml`): API lint/type/test/migration round-trip/OpenAPI drift, web lint/type/test/build/E2E, Docker build + boot
- [x] Encrypted backup + restore scripts; restore drill verified (row counts + RLS policies identical)
- [ ] Sentry SDK wiring (DSN setting exists; SDK not added until a DSN is available — B-08)
- [ ] Celery worker + outbox dispatcher (first needed in Phase 5)

## Phase 2 — Identity and tenancy [x]

- [x] users, user_identities, roles, permissions, role_permissions, user_platform_roles, user_sessions, otp_requests, login_events
- [x] agencies, agency_users, agency_branches, agency_documents (metadata table only), audit_logs
- [x] OTP login/registration (hashed codes, TTL, attempt limit, single use, rate limits)
- [x] Password login (Argon2id), password change revokes other sessions
- [x] Refresh-token rotation with reuse detection (revokes session)
- [x] Session list / device revocation, logout, login history
- [x] TOTP MFA; platform endpoints require MFA-verified session
- [x] RBAC catalog (code + frozen migration copy + drift test)
- [x] Tenant context from verified membership only; RLS on agencies, agency_users, agency_branches, agency_documents, audit_logs (FORCE RLS, non-owner runtime role)
- [x] Agency registration, profile, legal-info lock after verification, resubmission
- [x] Branches CRUD (deactivate; HQ protected)
- [x] Members: add by mobile, role change, suspend/remove, privilege-escalation guard, last-owner invariant
- [x] Admin: user search/suspend/reactivate (+session revocation), platform role grant, agency verify/reject/suspend/reactivate, audit log search
- [x] Security tests: cross-tenant reads/writes (API + raw SQL under RLS), IDOR, privilege escalation, MFA enforcement, token tampering, refresh reuse, append-only audit log, app role cannot bypass RLS
- [x] UI: public site (home + Jalali search form, honest empty results, OTP login, account + sessions), agency panel (login, onboarding, overview, profile/legal, branches, team, audit), admin console (login + MFA enrol/step-up, overview, agency verification, users, audit)
- [ ] Agency document upload (needs S3-compatible storage + file validation; table exists) → Phase 3 start
- [ ] Agency subscriptions / financial accounts / credit limits → Phases 6–7

## Test results (2026-12-10)

- API: 57 passed (pytest, real PostgreSQL 16 + Redis 7)
- Frontend unit/component: 27 passed (Vitest across 6 workspaces)
- E2E: 12 passed (Playwright, desktop + mobile viewports, against production builds)
- Lint/typecheck: ruff, mypy --strict, ESLint, tsc, Prettier — clean
- Docker Compose: all services healthy; OTP login → agency registration via Nginx verified

## Next: Phase 3 — Suppliers and catalog (exact tasks)

1. Object storage adapter (S3-compatible, MinIO in Compose) + validated upload endpoint for `agency_documents` (type sniffing, size limit, sha256, private bucket, signed URLs).
2. Models + migration: suppliers, supplier_users, supplier_contracts, supplier_documents, supplier_capabilities, provider_connections (credentials encrypted with an app KEK, never returned by the API).
3. Catalog: travel_products + flight/train/bus/hotel/tour/transfer detail tables, inventory (+ inventory_history), pricing_rules; RLS by owning supplier/agency; product visibility & moderation status.
4. Province/city reference data (+ domestic route seed) migration.
5. Supplier onboarding + verification (admin), product publishing APIs, inventory/price management with optimistic locking.
6. Tests: ownership/RLS, publishing state machine, price/inventory validation.
7. UI: supplier pages in agency dashboard, moderation in admin console.

Resume: `cd travelnet && make bootstrap && make db-roles && make migrate && make check`, then start item 1 above.
