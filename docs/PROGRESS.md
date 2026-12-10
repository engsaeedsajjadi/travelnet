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
- [x] Agency document upload → done in Phase 3
- [ ] Agency subscriptions / financial accounts / credit limits → Phases 6–7

## Phase 3 — Suppliers and catalog [x]

- [x] Reference data: 31 provinces, 36 cities, airport IATA codes only where verified (migration `d84b5b01bde3`)
- [x] suppliers, supplier_users, supplier_capabilities, supplier_contracts, supplier_documents, provider_connections
- [x] Supplier tenancy: `X-Supplier-ID` selects among verified memberships, `app.supplier_id` RLS context, roles supplier_owner/manager/operator, escalation guard, last-owner invariant; an agency owner can register the agency as a supplier
- [x] Admin: supplier verify/reject/suspend/reactivate; contracts (draft → active → terminated/expired, one active per supplier)
- [x] Provider connections: AES-256-GCM encrypted credentials bound to the row (write-only), enable only after a healthy check, circuit breaker + idempotent-only retries
- [x] travel_products + flight/train/bus/hotel/tour/transfer detail tables (composite FK pins the detail type), visibility public/b2b/private, cancellation rules
- [x] Publishing workflow: draft → pending_review → published/rejected → suspended/reinstated → archived; submit needs a verified supplier; publish needs an active contract; editing a live product sends it back to review; optimistic locking (version)
- [x] Inventory with append-only history (no UPDATE/DELETE grant), oversell-proof atomic holds (tested with 12 concurrent holds on 5 units), set-total guard, optimistic locking
- [x] Pricing rules (integer rials, channel all/b2c/b2b, unit-specific, priority) + quote endpoint (always `is_final=false`)
- [x] Public catalogue: browse/filter (service, city, route, IATA, date, Persian-normalised text), detail, availability, quote
- [x] Document upload for agencies and suppliers: content-sniffed PDF/PNG/JPEG, 10 MB limit, sha256, private local/S3 storage, authenticated download, admin review
- [x] Configurable integrations (development defaults, real values via env): generic HTTP SMS adapter, sandbox payment gateway with hosted test page, supplier adapter registry with `sandbox_demo`; production start-up guards; admin integrations page with SMS and payment tests; `python -m app.cli sms-test`
- [x] UI: supplier portal (registration, status, documents, contracts, products, capacity, pricing, API connections); admin (supplier verification + contracts + documents, product moderation, integrations); public search wired to the real catalogue + product page with quote
- [ ] Real PSP adapter (needs PSP choice + credentials — B-01), real supplier adapters (B-03..B-06)
- [ ] Supplier team management UI (API done), bulk inventory calendar editor → Phase 8

## Test results (2026-12-10, Phase 3)

- API: 110 passed (pytest, real PostgreSQL 16 + Redis 7); ruff, mypy --strict, `alembic check` clean
- Frontend unit/component: 31 passed (Vitest)
- E2E: 16 passed (Playwright, desktop + mobile, production builds)
- Live smoke: OTP login → supplier registration → admin MFA → verify → contract → hotel product → inventory → price → submit → publish → public search → quote (2 adults × 3,200,000 toman)

## Phase 4 — Marketplace [x]

- [x] Migration `e5a7mk000004`: partnerships, rfqs, rfq_offers, offer_revisions (append-only), price_locks, notifications; FORCE RLS on all; new permissions agency.marketplace.read / agency.partnerships.manage / agency.rfq.manage / supplier.partnerships.manage / supplier.offers.manage / admin.marketplace.read
- [x] B2B listing for verified agencies: public + b2b products, plus private products of suppliers with an active partnership (enforced in the `travel_products` RLS policy); b2b-channel quote (not final)
- [x] Partnerships: agency request or supplier invite, accept / reject / cancel / terminate, supplier-set commission (basis points, optimistic version check), re-request after closure; directories show public fields only
- [x] RFQs: audience all / partners / one supplier; matching (capability, partnership, target) is decided by RLS; deadline 30 min–30 days; Tehran-date validation
- [x] Offers: one live offer per supplier per RFQ; counter-offers both ways, supplier "agree", round numbers guard against stale actions, 20-round cap, validity expiry (lazy, re-checked under lock), withdraw / reject
- [x] Award: agency locks RFQ then offer, accepts, declines competitors and creates a price lock (amount, pax, dates; explicitly not a booking). DB guarantees one accepted offer per RFQ (tested with 4 concurrent accepts)
- [x] In-app notifications for every partnership / RFQ / offer event, mark read
- [x] UI: agency marketplace, supplier directory, partnerships, RFQ list/create/detail with negotiation, notifications; supplier RFQ inbox, offer form, negotiation, partnerships with invite + commission, notifications; admin read-only marketplace page
- [ ] Notification delivery over SMS / e-mail → Phase 7/9 (`channel` column reserved)

## Test results (2026-12-10, Phase 4)

- API: 121 passed (11 new marketplace tests: tenant isolation incl. raw RLS, audiences, negotiation, expiry, cancel, concurrent award); ruff, mypy --strict, `alembic check` clean; migration downgrade/upgrade round trip OK
- Frontend unit: 35 passed (Vitest); E2E agency + admin: 8 passed
- Live smoke (dev DB, data labelled «داده آزمون»): partnership at 3.5% → private product appears in the agency marketplace → RFQ for 40 guests → offer 85M → counter 80M → supplier agrees → agency accepts in the UI → price lock shown with "not yet a booking" notice

## Next: Phase 5 — Booking (exact tasks)

1. bookings + booking_items + passengers (encrypted national ID / passport), booking state machine (draft → pending_supplier → confirmed / rejected / cancelled / expired).
2. Create a booking from a catalogue quote (re-price, inventory hold with expiry) or by consuming an active price lock.
3. Supplier confirmation flow for request-mode products; instant-mode only through a verified adapter, never simulated as confirmed.
4. Idempotency-Key handling for booking creation; hold expiry job releases inventory.
5. Cancellation using product cancellation rules (penalty in basis points, integer rials).
6. Payment is NOT confirmation: payment intent recorded separately (Phase 6 settles).
7. Tests: oversell under concurrency, idempotent retries, expiry release, tenant scoping; UI for agency bookings and supplier confirmations.

Resume: `cd travelnet && make bootstrap && make db-roles && make migrate && make check`, then start item 1 above.
