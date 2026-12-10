# TravelNet 1.0 — Final implementation report

Date: 2026-12-10. Repository: github.com/engsaeedsajjadi/travelnet (private), branch `main`.
Phases 0–10 of the master prompt are complete. This report follows the ten headings the
prompt requires. Details live in `docs/PROGRESS.md` (per phase), `docs/DECISIONS.md`
(ADR-001…018), `docs/BLOCKERS.md`, and the topic guides under `docs/`.

## 1. Implemented modules

| Module                  | Backend (`apps/api/app/modules`)                                                                                                                                                                                                         | UI                                                                  |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| Identity and access     | `identity`: OTP + password login, Argon2id, JWT bound to sessions, refresh rotation with reuse detection, TOTP MFA for platform staff, login history, device revocation, suspension, RBAC catalogue                                      | login on all apps, sessions, team, admin users                      |
| Multi-tenant agencies   | `agencies`: registration, legal data, documents, verification workflow, branches, members and roles, suspension; FORCE RLS                                                                                                               | onboarding, settings, branches, team; admin agencies                |
| Suppliers               | `suppliers`: onboarding (hotel, airline/distributor, rail, bus, tour, transfer, agency-as-supplier), capabilities, contracts with commission, documents, encrypted API connections                                                       | supplier portal; admin suppliers                                    |
| Catalogue and inventory | `catalog`: product + per-service detail tables (flight, train, bus, hotel, tour, transfer), moderation, pricing rules per channel, inventory with history, validity, cancellation rules, visibility                                      | supplier products; admin catalogue; public search and product pages |
| Search                  | catalogue browse/search with filters, pagination, availability and live quote per date; provider adapter search with circuit breaker                                                                                                     | public `/search`, agency marketplace                                |
| B2B marketplace         | `marketplace`: discovery, partnerships with commission, RFQs, offers, counter-offers, revisions, award → price lock, notifications                                                                                                       | agency marketplace; supplier RFQs                                   |
| Booking engine          | `bookings`: state machine, idempotent create, allotment vs supplier confirmation, holds with expiry, passengers, events, cancellation with penalties, price-lock bookings, B2C bookings                                                  | agency bookings; supplier inbox; customer account; admin bookings   |
| Financial core          | `finance`: double-entry ledger with DB-enforced balance, wallets, credit limits, gateway and wallet payments, recognition with commissions, refunds, PSP settlements, supplier payouts (records only), reconciliation views, VAT payable | agency finance; supplier finance; admin finance desk                |
| Subscriptions           | `subscriptions`: admin-defined plans, trial/free/paid lifecycle, renewals, grace, expiry, plan change, invoices with VAT, limits and enforcement switch, e-invoice export                                                                | agency/supplier subscription; admin plans                           |
| CRM                     | `crm`: customers, contacts, encrypted national ID with audited reveal, notes/calls/meetings/tasks, assignment, travel history by mobile                                                                                                  | agency CRM                                                          |
| Support and disputes    | `support`: tickets with SLA, attachments, internal notes; disputes with evidence, supplier response, platform decision and ledger refund                                                                                                 | support and disputes on all three apps                              |
| Administration          | admin endpoints across modules, audit log, integrations console                                                                                                                                                                          | admin dashboard (13 pages)                                          |
| Notifications           | in-app notifications + SMS/e-mail outbox with retries (`notifications`)                                                                                                                                                                  | notification pages                                                  |
| Integrations            | `integrations/`: generic HTTP SMS, SMTP e-mail, generic PSP adapter, sandbox gateway, travel provider framework (registry, capabilities, credential vault, health check, circuit breaker, demo adapter), S3 storage                      | admin integrations                                                  |
| Agency dashboard KPIs   | `dashboard`                                                                                                                                                                                                                              | agency home                                                         |

## 2. Working features (MVP acceptance list)

| #   | MVP criterion                                  | Status                                                            |
| --- | ---------------------------------------------- | ----------------------------------------------------------------- |
| 1   | A user can register                            | Done (mobile OTP; password optional)                              |
| 2   | An agency can register and be verified         | Done (documents, admin verification with reason and audit)        |
| 3   | A supplier can register and publish services   | Done (contract required; products moderated before publishing)    |
| 4   | Agencies can discover each other / suppliers   | Done (supplier directory, partnerships)                           |
| 5   | Agencies can create RFQs                       | Done                                                              |
| 6   | Suppliers can submit offers                    | Done (with counter-offers and revision history)                   |
| 7   | Agencies can accept offers                     | Done (award creates a price lock, then a booking)                 |
| 8   | A booking can be created and tracked           | Done (B2B and B2C, events, cancellation)                          |
| 9   | Payment can be safely simulated in test        | Done (sandbox gateway, labelled; never in production)             |
| 10  | Financial entries balance                      | Done (DB-enforced; checked by tests and the restore drill)        |
| 11  | A customer can browse public services          | Done (search, product, booking and payment, account)              |
| 12  | Admins can manage the platform                 | Done (MFA-protected admin dashboard)                              |
| 13  | Tenant isolation is tested                     | Done (API and raw SQL under RLS)                                  |
| 14  | Docker deployment works                        | Done (CI builds and boots the stack, and the staging TLS overlay) |
| 15  | Automated tests pass                           | Done (see 5)                                                      |
| 16  | Production integration blockers are documented | Done (`docs/BLOCKERS.md`, `docs/integrations/README.md`)          |

Instant booking follows: search → quote (price revalidated server-side) → availability →
hold → booking → payment → server-side verify → confirmation from allotment or supplier →
ledger → notification. A payment never confirms a booking by itself; a payment arriving
for a closed booking is returned as an overpayment.

## 3. Database tables

PostgreSQL 16, 10 Alembic migrations, 59 tables (plus `alembic_version`), UUID keys, FKs,
check and unique constraints, FORCE row-level security on tenant data, append-only audit,
messages and evidence. ERD and data dictionary: `docs/database/README.md`.

`agencies, agency_branches, agency_documents, agency_users, audit_logs, booking_events,
booking_items, booking_passengers, bookings, bus_details, cities, crm_activities, crm_contacts,
crm_customers, dispute_evidence, disputes, flight_details, hotel_details, inventory,
inventory_history, journal_entries, journal_lines, ledger_accounts, login_events,
notification_deliveries, notifications, offer_revisions, otp_requests, partnerships, payments,
permissions, price_locks, pricing_rules, provider_connections, provinces, refunds, rfq_offers,
rfqs, role_permissions, roles, subscription_invoices, subscription_plans, subscriptions,
supplier_capabilities, supplier_contracts, supplier_documents, supplier_payouts,
supplier_users, suppliers, support_messages, support_tickets, tour_details, train_details,
transfer_details, travel_products, user_identities, user_platform_roles, user_sessions, users`

Where the prompt's suggested names differ (e.g. `financial_accounts` → `ledger_accounts`,
`tickets` → `support_tickets`, `customers` → `crm_customers`, `settlements` → payment
settlement entries + `supplier_payouts`), the reason is in the ADRs. Idempotency keys are
columns with unique constraints on the owning tables rather than a separate table.

## 4. API endpoint coverage

REST under `/api/v1`, OpenAPI 3 (`packages/contracts/openapi.json`, typed TS client generated
from it; CI fails if it is stale). 246 operations on 215 paths:

| Group                    | Operations | Covers prompt groups                                                                                                                                              |
| ------------------------ | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/auth`, `/users`        | 14         | auth, users                                                                                                                                                       |
| `/agencies`, `/branches` | 59         | agencies, branches, bookings, passengers, payments, refunds, finance, commissions, customers (CRM), subscriptions, support, disputes, notifications (agency side) |
| `/suppliers`             | 69         | suppliers, products, inventory, offers, bookings, finance, settlements, subscriptions, support, disputes, integrations (supplier side)                            |
| `/catalog`, `/reference` | 6          | search, products (public)                                                                                                                                         |
| `/marketplace`           | 16         | marketplace, rfqs, offers, partnerships                                                                                                                           |
| `/me`                    | 19         | customer bookings, payments, support, disputes, notifications                                                                                                     |
| `/subscription-plans`    | 1          | subscriptions                                                                                                                                                     |
| `/admin`                 | 62         | admin for every module, integrations                                                                                                                              |

Plus the payment callback and gateway pages (not in the schema). Conventions: structured
errors with request ids, pagination, validation, idempotency keys, rate limits. Every
operation except the documented public ones refuses anonymous callers (tested for all 246).

## 5. Test results (release run, 2026-12-10)

- API (pytest, real PostgreSQL + Redis): **195 passed**.
- Frontend unit/component (Vitest): **54 passed**.
- End to end (Playwright, desktop + mobile): web 16, agency 8, admin 2 — **26 passed**.
- Migrations: base → head → base → head and `alembic check` clean (CI and local).
- Static checks: ruff, mypy strict, ESLint, tsc, Prettier clean.
- Load: public search 216 req/s at 32 clients (p95 400 ms) on the development VM; 60
  concurrent bookings for 3 remaining units → 3 confirmed, 57 refused, no oversell.
- Backup/restore drill: encrypted backup restored and verified (60 tables identical, ledger
  balanced, RLS forced).
- CI on GitHub Actions: api, web, e2e and docker jobs green (release commit `bd53788`),
  including a staging boot with TLS, the scheduler and the payment callback route.
- Defects found and fixed in this phase: catalogue N+1 queries; PSP callback routed to the
  web app by nginx; root-owned e-invoice volume; scheduler inheriting the API healthcheck.

## 6. Security test results

See `docs/security/README.md`. Summary: all 246 operations refuse anonymous access except the
public list; cross-tenant access, IDOR, privilege escalation, duplicate payments, callback
replay, amount tampering, concurrent spending and overselling are covered by tests that pass;
`pip-audit` and `pnpm audit` report no known vulnerabilities; secret scan found only
documented development placeholders; ruff bandit rules clean; CSP added to the web apps.
Not done: an external penetration test.

## 7. Deployment status

- Development: `docker compose up` (and local `make dev`) working.
- Staging/production: `infrastructure/deploy/docker-compose.prod.yml`, TLS Nginx template,
  `production.env.example`, scheduler service, backups and runbooks
  (`docs/deployment/README.md`). CI boots this overlay as staging with self-signed
  certificates on every push.
- Not deployed to a real server: hosting, domains and certificates are owner decisions
  (B-08).

## 8. External integrations still requiring credentials

| Integration                       | Ready in code                                                   | Needed from the owner                                                   |
| --------------------------------- | --------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Payment gateway (Shaparak PSP)    | generic `http` PSP adapter, sandbox for testing                 | PSP contract, merchant/terminal ID, API key, API docs, test environment |
| SMS (OTP + notifications)         | generic `http` SMS adapter                                      | provider account, API key, sender line, OTP template approval           |
| E-mail                            | SMTP adapter                                                    | SMTP server / relay credentials, sender domain with SPF/DKIM            |
| Object storage                    | S3-compatible backend                                           | bucket, keys, endpoint                                                  |
| Error reporting                   | Sentry-compatible SDK                                           | DSN                                                                     |
| Tax / e-invoices (سامانه مودیان)  | VAT setting, seller data, JSON export for the accountant        | accountant's VAT rules; memory ID and signing key for direct submission |
| Flights, rail, bus, hotels (live) | provider framework + demo adapter; manual catalogue works today | supplier/distributor contracts, API specs, credentials, certification   |

None of these is reported as operational until its admin test succeeds with real accounts.

## 9. Known limitations

- No live supplier API adapter yet (contracts needed); live inventory comes from the manual
  catalogue and TravelNet allotments.
- A booking holds items of one supplier; multi-supplier orders are separate bookings.
- No booking change requests and no generated vouchers / travel documents yet.
- No WebSocket push; dashboards refresh by polling (60 s) and on navigation.
- Celery is not used: periodic work runs in the `scheduler` service (Redis-locked jobs).
- UI uses the project's own component library (`packages/ui`) rather than shadcn/ui, and no
  chart library yet (KPI cards, no Recharts charts).
- Public site has no terms and privacy pages (legal text must come from counsel).
- Subscription discounts / coupons are not implemented; plan changes are not prorated.
- VAT applies only to TravelNet's own invoices; VAT on bookings and direct tax-portal
  submission wait for the accountant.
- `CREDENTIALS_KEK` rotation needs a re-encryption job; Next.js CSP still allows inline
  scripts (nonce strategy pending).
- Supplier team management UI and bulk inventory calendar editor (APIs exist).
- Load figures come from a small development VM, not production hardware.
- Legal and regulatory review (Enamad, licensing, data protection) not done (B-07).

## 10. Exact next steps

1. Owner: choose PSP and SMS provider, set up SMTP and S3, fill
   `/etc/travelnet/travelnet.env`, and run each admin integration test.
2. Owner + accountant: VAT rules, seller details, e-invoice route (B-07).
3. Owner: hosting, three domains, certificates; deploy staging with
   `docs/deployment/README.md`, run the load test there, then a restore drill.
4. Engineering: first live supplier adapter once a contract and API docs exist.
5. Engineering: booking change requests, vouchers/documents, terms and privacy pages,
   subscription discounts, supplier team UI and bulk inventory editor, KEK rotation job,
   nonce-based CSP, WebSocket notifications, charts on dashboards.
6. Before commercial launch: external penetration test and legal review.
