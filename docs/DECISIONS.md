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

## ADR-010 Supplier tenancy

- Suppliers are a second tenant type next to agencies, with their own memberships
  (`supplier_users`) and roles (scope `supplier`). The API sets `app.supplier_id` from a verified
  membership (`X-Supplier-ID` only selects); RLS policies use `app_current_supplier_id()`.
- An agency can also be a supplier (`suppliers.agency_id`, unique), registered only by the
  agency's owner. Agency and supplier contexts stay separate so permissions never mix.

## ADR-011 Catalogue model

- One `travel_products` header plus one detail table per service. Detail tables carry
  `(product_id, service_type)` with a composite FK to `travel_products(id, service_type)` and a
  fixed CHECK, so a hotel detail can only belong to a hotel product.
- Visibility (`public` / `b2b` / `private`) and status are enforced in RLS, not only in queries.
- Inventory counters change only through conditional atomic UPDATEs (oversell impossible even
  under concurrency; `held + sold <= total` CHECK as backstop) and every change appends to
  `inventory_history`, which the runtime role cannot update or delete.
- Prices are pricing rules in integer minor units; a quote is indicative (`is_final=false`)
  until revalidated at booking (Phase 5).

## ADR-012 Configurable integrations with development defaults

- SMS uses a generic, configuration-driven HTTP adapter: most providers can be connected with
  env values only. Payment gateways and supplier APIs need one adapter class each (their
  protocols differ), behind the `PaymentGateway` and `TravelProvider` interfaces.
- Development defaults (`console` SMS, `sandbox` payment, `sandbox_demo` supplier, local
  storage, built-in credential key) are labelled in API/UI and rejected at start-up when
  `APP_ENV=production`.
- Supplier credentials are encrypted with AES-256-GCM under `CREDENTIALS_KEK`, with the row
  identity as associated data, and are never returned or logged.

## ADR-013 Marketplace tenancy and RLS without recursion

- Every marketplace row carries both `agency_id` and `supplier_id` (copied from the RFQ when an offer is created). Policies compare these columns directly, so `rfqs` can reference `rfq_offers` in its policy while `rfq_offers` never references `rfqs` in USING; Postgres would otherwise report infinite recursion.
- Which supplier sees an RFQ is decided by RLS (capability, active partnership, or explicit target), not by application filters.
- Suppliers may read verified agencies (new `marketplace_directory` policy) and anyone may read capabilities of verified suppliers. The API only returns public fields (name, province, city); legal identifiers are never selected in supplier context.
- Cross-tenant notifications are written with a Core INSERT without RETURNING (same pattern as audit logs); the insert policy only requires an authenticated context.

## ADR-014 Negotiation and award

- The agency always makes the final award. A supplier who agrees to a counter-offer returns the offer to the agency at that amount. Reason: suppliers have no UPDATE right on RFQs, so lock order is always RFQ → offer and only the agency side takes the RFQ lock (no deadlock cycle).
- Each action carries the `round` the caller saw; a mismatch is `409 stale_round`.
- Expiry is applied lazily at the start of every marketplace request and re-checked under the row lock; no background job is needed for correctness.
- Award creates a `price_lock` (valid until the supplier's validity). It reserves no inventory and confirms nothing; Phase 5 consumes it when creating a booking.
- Partial unique indexes enforce one live offer per supplier per RFQ and one accepted offer per RFQ.

## ADR-015 Booking engine

- **Allotment confirmation.** An instant-mode product whose capacity is managed in TravelNet is confirmed immediately by selling from that capacity. The supplier published and committed those units itself, so this is a real confirmation (`confirmation_source = allotment`), not a simulated one. Everything else (request mode, no TravelNet capacity, price locks) waits for the supplier (`confirmation_source = supplier`). No external supplier API is called or pretended.
- **Inventory elevation.** Inventory rows belong to the supplier tenant. The booking service switches to the platform RLS context only inside `inventory_scope`, only around the catalogue's atomic conditional UPDATEs, after the product, price and supplier were checked in the caller's own context. The previous context is restored afterwards.
- **Idempotency.** The booking row (unique on created_by + Idempotency-Key, with a request hash) is inserted in a savepoint before any inventory moves. A concurrent duplicate blocks on the unique index and then replays the committed booking.
- **Payment is not confirmation.** `payment_status` is independent of `status`; nothing in Phase 5 moves money.
- **Snapshots.** Items copy title, price lines and cancellation rules at booking time, so later catalogue edits do not change existing bookings.
- **Expiry** is lazy (on list/detail reads, `FOR UPDATE SKIP LOCKED`) plus a CLI job for cron; correctness does not depend on the job.

## ADR-016 Finance ledger

- **Double entry, integer rials.** Every money movement is one balanced journal entry. Balances are sums of lines, never stored. DB constraint triggers (deferred, checked again before commit) reject an unbalanced entry or an account going below its floor, so a bug in the app cannot break the books.
- **Money map.** Top-up: gateway_clearing → agency wallet. Pay from wallet: wallet → unearned. Pay on gateway: gateway_clearing → unearned. Recognition (confirmed AND paid): unearned → supplier payable (net) + commission revenue (contract bps) + agency wallet (partnership bps). Close of a paid booking: penalty kept, the refund reverses each share in proportion (or releases unearned) to the agency wallet (B2B) or refunds_payable (B2C). Gateway refund: refunds_payable → gateway_clearing. PSP settlement: gateway_clearing → bank. Supplier payout: supplier payable → bank.
- **Commission semantics.** Snapshotted on the booking at creation. The partnership commission is what the agency earns on sales with that supplier (as documented in Phase 4), so it is credited to the agency wallet at recognition.
- **Payment ≠ confirmation.** Gateway results are verified server-side, once (row lock, `pending` only). A payment that arrives after the booking was paid or closed is an overpayment and is returned.
- **Refunds.** B2B always to the wallet (instant, no gateway risk). B2C through the gateway in a separate step that is committed as `processing` before the gateway call, so a crash can never refund twice.
- **Payouts are records only.** TravelNet never initiates or simulates a bank transfer; staff record a transfer already made, with its bank reference (unique), limited to what is due.
- **Unpaid penalties** on an unpaid confirmed booking are shown but not collected automatically (needs a collection policy decision).

## ADR-017 Subscriptions, CRM, support and disputes

- **Plans are data.** Platform finance staff define plans (audience agency or supplier, price per 1/3/6/12 months in integer rials, trial days, limits). No price lives in code; a plan starts as draft and is visible only when active.
- **Lifecycle.** At most one live subscription per tenant (trialing, incomplete, active, past_due), enforced by partial unique indexes and an advisory lock. Trial once per tenant. A free plan is active at once with a `free` invoice and no ledger entry. A paid plan starts `incomplete` with an invoice due now; paying an invoice makes the subscription active for exactly that invoice's period. At period end the next invoice is issued and the status becomes past_due; after `SUBSCRIPTION_GRACE_DAYS` (default 7) unpaid it expires and open invoices are voided. Cancel = at period end (an incomplete one is cancelled at once). A plan change takes effect now, with **no proration** (the old subscription is cancelled and its open invoices voided). Transitions run lazily on reads and from `python -m app.cli run-subscriptions` (cron); both are idempotent (one invoice per period start).
- **Invoices.** Numbered from a DB sequence (`INV-00000001`), immutable plan snapshot, `tax_amount` = 0 until the accountant answers (B-07; سامانه مودیان not integrated).
- **Money map.** Wallet: agency wallet → subscription_revenue. Gateway: gateway_clearing → subscription_revenue (payment purpose `subscription`). A second gateway payment for the same invoice, or one after it was voided, is credited to the tenant (agency wallet / supplier payable), never lost. Suppliers pay on the gateway only (they have no wallet).
- **Limits.** Agency: members, branches, monthly bookings (Jalali month, Tehran time). Supplier: members, products. Checked server-side on create (`409 plan_limit_reached`). Without an entitled subscription nothing is blocked unless `SUBSCRIPTION_ENFORCEMENT=true` (`402 subscription_required`); default off so existing tenants keep working until plans and prices are published.
- **CRM** belongs to the agency (RLS by agency). National ID encrypted (AES-GCM, tenant-bound AAD), last 4 shown, every reveal audited. Bookings are linked by matching the booking contact mobile (no FK, so CRM never changes bookings).
- **Support.** Tickets from agency, supplier or customer; SLA hours per priority from settings; internal notes are platform-only; messages are append-only; staff names are hidden from requesters.
- **Disputes.** Only the buyer (agency or customer) opens one, on a confirmed or cancelled booking with money paid and not yet refunded; one active dispute per booking. The supplier can respond and add evidence; evidence is append-only. Platform decides refund (amount ≤ refundable) or rejection. **Default policy: a refund is borne by the supplier** (debit of its payable if the booking was recognised, otherwise of unearned) and goes to the agency wallet (B2B) or the gateway refund queue (B2C). This is a business default the owner may change.

## ADR-018 Configuration-driven integrations (Phase 9)

- **Adapters by configuration.** SMS (`http`), e-mail (`smtp`) and payment (`http`) adapters read every URL, request body and response field from settings, so the owner connects a provider by editing `.env` without code. Templates are JSON; placeholders are substituted inside parsed string leaves only, so payer- or PSP-supplied values can never change the request structure. A leaf that is exactly one placeholder keeps its type (amounts are numbers).
- **Configured ≠ verified.** The admin console labels each adapter as development default or configured; an integration is reported as working only after its test succeeds with the owner's real account. Production refuses the sandbox gateway and non-https PSP URLs.
- **Callback.** `/payments/callback` accepts GET and form POST, reads only the token from the configured parameter names and verifies server-to-server. The PSP's own status field is ignored.
- **Notification outbox.** `notify()` writes the in-app notification and, for configured kinds, one outbox row per channel in the same transaction. A scheduler drains the outbox outside any transaction with retry and backoff. Recipients (customer, or the tenant owner) are resolved at send time; only masked addresses are stored. The outbox is platform-only under RLS. A crash between send and mark can send one message twice; that is accepted over losing it.
- **VAT.** `VAT_RATE_BPS` (default 0) applies to TravelNet's own invoices, is fixed on the invoice at issue and posted to `vat_payable`. VAT on bookings waits for the accountant (B-07).
- **E-invoices.** No direct tax-portal submission without the company's memory ID and signing key. `EINVOICE_MODE=export` writes each paid invoice once as JSON in TravelNet's own documented format for the accountant.
- **Scheduler.** One `scheduler` service runs all periodic jobs with a Redis lock per job, so replicas are safe; every job is also a CLI command.
