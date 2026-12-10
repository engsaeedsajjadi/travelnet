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

## Phase 5 — Booking [x]

- [x] Migration `f6b8bk000005`: bookings, booking_items, booking_passengers, booking_events (append-only); FORCE RLS (parties only: agency, supplier, B2C customer, platform); no DELETE on bookings, no UPDATE/DELETE on items/passengers/events; permissions supplier.bookings.manage, admin.bookings.read
- [x] One booking = one supplier. Created from catalogue items (re-priced server-side: per unit when units are booked, otherwise per passenger; b2b or b2c channel) or by consuming an active price lock
- [x] States: pending_supplier → confirmed / rejected / cancelled / expired; confirmed → cancelled. Every change writes a booking_event and notifies the other side
- [x] Confirmation: instant products with TravelNet-managed capacity are confirmed from the supplier's own published allotment (source `allotment`); request-mode products, products without TravelNet capacity and price-lock bookings hold capacity and wait for the supplier (source `supplier`). Nothing is confirmed through an external supplier API (none is connected)
- [x] Idempotency-Key required on create; same key + same body replays (200), different body → 409 idempotency_conflict; tested with 4 concurrent retries
- [x] Inventory moved only by atomic conditional UPDATEs (hold → sell, release, unsell) with inventory_history; 12 concurrent bookings on 5 rooms → exactly 5 succeed
- [x] Hold window: min(BOOKING_HOLD_MINUTES, start of service day in Tehran), at least 15 min; expiry is lazy on reads and via `python -m app.cli expire-bookings` (cron)
- [x] Cancellation quote/penalty from per-item snapshots of the product's cancellation rules (integer bps; non-refundable or already started = 100%); free while pending. Not final: settlement is Phase 6
- [x] Passenger documents (Iranian national ID with check digit, or passport) AES-GCM encrypted; responses show last 4 digits; full view is security-audited
- [x] payment_status stays `unpaid`; payment never confirms a booking
- [x] B2C: `/me/bookings` for signed-in customers, public products only, B2C price
- [x] B2B availability endpoint for agencies (`/marketplace/products/{id}/availability`)
- [x] UI: agency booking form (from marketplace product or RFQ price lock), bookings list/detail with cancellation quote; supplier bookings inbox with confirm/reject; admin read-only bookings page
- [x] Customer-facing booking pages on the public web app (Phase 8)
- [ ] Real supplier API confirmation (adapter per supplier) → Phase 9, needs real credentials

## Test results (2026-12-10, Phase 5)

- API: 138 passed (17 new booking tests: allotment/supplier confirmation, reject, validation, RBAC, idempotent replay + concurrent replays, concurrent oversell, hold expiry + CLI, penalties, price lock, B2C, document audit, tenant isolation incl. raw RLS); ruff, mypy, `alembic check` clean
- Frontend unit: 40 passed; E2E agency + admin: 8 passed
- Live smoke (dev DB, data labelled «داده آزمون»): instant booking of 2 rooms confirmed from allotment → request booking pending → supplier confirms with its own reference → agency gets cancellation quote (10%) and cancels → admin sees both

## Phase 6 — Finance [x]

- [x] Double-entry ledger (`ledger_accounts`, `journal_entries`, `journal_lines`) in integer minor units; balances are always computed from lines (no balance column)
- [x] Deferred constraint triggers: every entry balances; no account goes below its floor (wallet: −credit limit; payables/clearing may go negative). Entries, lines and payouts are append-only (no UPDATE/DELETE grant); only `credit_limit` is updatable on accounts
- [x] Exactly-once posting by unique `source_key`; account rows locked in id order (no deadlocks, no double spend)
- [x] Agency wallet: gateway top-up, statement, credit limit set by finance staff (audited with reason)
- [x] Booking payment from wallet (immediate) or gateway (redirect). Gateway callback trusts nothing from the browser: server-side verify, row lock, only `pending` payments are processed. Payment never confirms a booking
- [x] Commission snapshot at booking: platform bps + settlement days from the supplier contract, agency bps from the active partnership (B2B). Recognition only when a booking is confirmed AND paid: unearned → supplier payable (net) + commission revenue + agency wallet (partnership commission)
- [x] Close of a paid booking (cancel / reject / expire): penalty kept, refund reverses each share proportionally; B2B refunds to wallet, B2C refunds queued for the gateway (`python -m app.cli process-refunds` or admin button; marked `processing` and committed before the gateway is called)
- [x] Overpayment (gateway completes after the booking was paid or closed) is credited back, never lost
- [x] PSP settlement (gateway → bank) and supplier payouts are **records of real bank transfers** with a unique bank reference; payouts limited to the due amount (service date + settlement days). TravelNet never initiates or simulates transfers
- [x] Admin finance desk: books overview + trial balance, refund queue, PSP settlement, supplier positions + payout, credit limits, journal entries
- [x] UI: agency `/finance` (wallet, top-up, statement, payments) and pay buttons on booking detail; supplier `/supplier/finance`; admin `/finance`. Sandbox clearly labelled
- [ ] Invoices with Iranian tax fields (VAT, سامانه مودیان) → needs the user's accountant (B-07)
- [ ] Real PSP adapter → needs PSP contract (B-01)
- [ ] Automatic collection of a penalty on an unpaid confirmed booking (today it is shown, not collected)

## Test results (2026-12-10, Phase 6)

- API: 153 passed (15 new finance tests: top-up + double callback, idempotency conflict, wallet pay + recognition, insufficient funds + credit limit, concurrent wallet spend, gateway pay + supplier confirm + partnership commission + penalty split, failed/cancelled payments, reject refund, overpayment, B2C gateway refund via CLI, PSP settlement + payout limits and duplicates, tenant isolation + RBAC + raw RLS, append-only grants, DB-level unbalanced/overdraft rejection); ruff, mypy, `alembic check` clean
- Frontend unit: 45 passed; lint, typecheck, prettier clean
- Live smoke (dev DB): agency tops up through the sandbox gateway page → returns with a verified banner → pays a booking from the wallet → supplier sees its net share → admin sees balanced books

## Phase 7 — Subscriptions, CRM, support, disputes [x]

- [x] Migration `h8d0sp000007`: subscription_plans, subscriptions, subscription_invoices (+ number sequence), crm_customers/contacts/activities, support_tickets/messages, disputes, dispute_evidence; FORCE RLS on all; append-only messages and evidence; payments gain `supplier_id` + `subscription_invoice_id`; new permissions and grants
- [x] Plans defined by platform staff (no prices in code); trial / free / paid lifecycle, renewal invoices, grace, expiry, cancel at period end, plan change without proration (ADR-017)
- [x] Invoices paid from the agency wallet or the gateway (agency and supplier); double callbacks and second payments are safe; `python -m app.cli run-subscriptions` cron
- [x] Plan limits enforced server-side (members, branches, Jalali-month bookings, supplier members/products); `SUBSCRIPTION_ENFORCEMENT` switch (default off)
- [x] Agency CRM: customers (person/company), contacts, notes/calls/meetings/tasks, assignee, tags, encrypted national ID with audited reveal, bookings by mobile
- [x] Support tickets for agencies, suppliers and customers with attachments, SLA state, internal notes, staff queue
- [x] Disputes: buyer opens, supplier responds, evidence files, platform review and decision; refund posted to the ledger and charged to the supplier by default
- [x] UI: agency `/subscription`, `/crm`, `/crm/[id]`, `/support`, `/disputes` and "ثبت اعتراض" on booking detail; supplier `/supplier/subscription`, `/supplier/support`, `/supplier/disputes`; admin `/plans`, `/support`, `/disputes`
- [ ] Tax on invoices / سامانه مودیان → accountant (B-07)
- [ ] Notifications over SMS / e-mail → Phase 9 (in-app only today)

## Test results (2026-12-10, Phase 7)

- API: 175 passed (22 new: plans admin and visibility, wallet + gateway payment, renewal/grace/expiry, trial once, free plan, cancel, second payment to wallet, limits + enforcement, supplier gateway-only, CLI, CRM encryption/audit/tasks/isolation, tickets internal notes/SLA/attachments/isolation, disputes B2B and B2C refunds through the ledger, reject/withdraw, raw RLS); ruff, mypy, `alembic check` clean; migration round trip OK
- Frontend unit: 30 passed; lint, typecheck, prettier clean
- Live smoke (dev DB, data labelled «داده آزمون»): agency on a trial plan, CRM customer with task and audited ID reveal, ticket conversation with staff, dispute answered by the supplier and decided by admin with a partial refund to the agency wallet; supplier pays its subscription through the sandbox gateway

## Phase 8 — Frontends [x]

- [x] Public web: product page links to online booking; `/book/[id]` (login gate, Jalali service date, passengers, contact; one idempotency key per attempt); contact name defaults to the lead passenger
- [x] Customer account: `/account/bookings` list and detail (sandbox gateway pay, payment return banner, cancellation quote/cancel, open a dispute), `/account/support`, `/account/disputes`; safe `next` redirect after login
- [x] Shared support module in `@travelnet/ui/app` (tickets, disputes, open dispute) for agency, supplier and customer; passenger and payment helpers moved to `@travelnet/shared`
- [x] Agency home KPIs: `GET /agencies/current/dashboard` (Jalali-month bookings and confirmed amount, pending supplier, unpaid, next 7 days, wallet only with finance permission, my/overdue tasks, open tickets, active disputes, subscription)
- [x] Accessibility: skip link, focus management and Escape in the mobile drawer, scroll lock, sticky scrollable sidebar, aria labels
- [x] E2E (Playwright): customer login/account/support/redirect safety; agency workspace (CRM, task, ticket, KPIs, subscription), plus existing flows
- [ ] Supplier team management UI and bulk inventory calendar editor → Phase 10 backlog

## Test results (2026-12-10, Phase 8)

- API: 176 passed (dashboard KPIs, permission-gated wallet, tenant isolation); ruff clean; `alembic check` no changes (no schema change)
- Frontend unit: contracts 4, shared 13, ui 8, admin 2, web 5, agency 22; lint, typecheck, prettier clean
- E2E: web 16, agency all specs, admin 2 passed against local dev servers
- Live smoke on desktop and mobile: product → OTP login → booking → sandbox gateway pay («پرداخت با موفقیت تأیید شد») → dispute; agency KPIs and mobile menu

## Phase 9 — Integrations [x]

- [x] Generic PSP adapter `PAYMENT_GATEWAY=http` (request / start GET or POST / verify with amount check / optional refund; rial or toman; JSON or form); callback by GET or form POST with configurable token fields; admin gateway test works with any adapter
- [x] Plain-text SMS for notifications (`SMS_HTTP_TEXT_*`), e-mail adapter (console / SMTP) with admin test
- [x] Notification outbox: SMS + e-mail copies of in-app notifications (configurable kinds, texts, switches), retries with backoff, masked recipients, platform-only RLS; customers now get booking notifications
- [x] VAT on TravelNet invoices (`VAT_RATE_BPS`, default 0) posted to `vat_payable`; seller details; e-invoice JSON export queue (`EINVOICE_MODE=export`, `app.cli export-einvoices`)
- [x] `scheduler` service in Docker Compose for all periodic jobs (Redis lock per job)
- [x] Admin integrations page: e-mail, tax / e-invoice and outbox cards; e-mail test
- [ ] Real accounts (PSP, SMS line, SMTP, tax portal) → owner fills `.env`; then run each admin test
- [ ] Supplier API adapters → one per contracted supplier (needs their docs and test credentials)

## Test results (2026-12-10, Phase 9)

- API: 192 passed (16 new: PSP adapter request/verify/refund/amount tampering/toman conversion/form POST start, top-up through the PSP with a form-POST callback, failed verify, admin gateway test, production https guard, notification delivery SMS + e-mail, retry/failed/skipped, kind filter, outbox RLS, VAT + ledger + e-invoice export once, scheduler lock); ruff, mypy, `alembic check` clean; migration round trip OK
- Frontend: unit tests, lint, typecheck, prettier clean

## Phase 10 — Quality and release [x]

- [x] Security review: anonymous call to every OpenAPI operation (`tests/test_security.py`), forged token + foreign tenant header, error responses leak nothing; CSP on the three Next apps; Python and npm dependency audits in CI (no known vulnerabilities); secrets scan of tracked files and history (dev/test placeholders only)
- [x] Load test (`tests/load/loadtest.py`): catalog N+1 removed (search 90.6 → 215.7 rps, p95 804 → 400 ms on the dev VM); concurrent booking of the last 5 units: 3 confirmed + 57 rejected, no oversell
- [x] Indexes: migration `j0q1ix000009` (pg_trgm search index, partial index for public recent products); migration round trip and `alembic check` clean
- [x] Backup / restore drill with `scripts/verify-restore.sh` (revision, row counts of 60 tables, ledger balance, forced RLS): RESTORE VERIFIED
- [x] Defects fixed: PSP callback was routed to the web app by nginx; root-owned e-invoice volume in the API image; scheduler inherited the API HTTP healthcheck
- [x] Staging / production templates: `infrastructure/deploy/docker-compose.prod.yml`, `production.env.example`, TLS nginx template; Sentry (optional, no PII); CI boots the staging overlay with TLS
- [x] Release docs: `docs/deployment`, `docs/security`, `docs/testing`, `docs/FINAL_REPORT.md`
- [ ] Supplier team management UI and bulk inventory calendar editor → backlog (see FINAL_REPORT)
- [ ] `v1.0.0` git tag → after the owner approves the release

Full results: [FINAL_REPORT.md](FINAL_REPORT.md).
