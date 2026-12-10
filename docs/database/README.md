# Database

PostgreSQL 16. UUID primary keys, `timestamptz` (UTC), named constraints, Alembic migrations in
`apps/api/migrations/versions`. Roles: `travelnet_owner` (owns schema, runs migrations),
`travelnet_app` (runtime; no BYPASSRLS; no UPDATE/DELETE on `audit_logs`; read-only on RBAC
catalog), `travelnet_backup` (read-only, BYPASSRLS, used only by `scripts/backup.sh`).

## ERD (Phase 2)

```mermaid
erDiagram
  users ||--o{ user_identities : has
  users ||--o{ user_sessions : has
  users ||--o{ login_events : has
  users ||--o{ user_platform_roles : granted
  roles ||--o{ user_platform_roles : ""
  roles ||--o{ role_permissions : ""
  permissions ||--o{ role_permissions : ""
  agencies ||--o{ agency_users : members
  users ||--o{ agency_users : ""
  roles ||--o{ agency_users : "agency role"
  agencies ||--o{ agency_branches : has
  agency_branches ||--o{ agency_users : "assigned"
  agencies ||--o{ agency_documents : has
  agencies ||--o{ audit_logs : "tenant trail"
```

## ERD (Phase 3: suppliers and catalogue)

```mermaid
erDiagram
  provinces ||--o{ cities : has
  suppliers ||--o{ supplier_users : members
  users ||--o{ supplier_users : ""
  suppliers ||--o{ supplier_capabilities : offers
  suppliers ||--o{ supplier_contracts : signs
  suppliers ||--o{ supplier_documents : uploads
  suppliers ||--o{ provider_connections : "API creds (encrypted)"
  agencies |o--o| suppliers : "agency as supplier"
  suppliers ||--o{ travel_products : owns
  travel_products ||--o| flight_details : ""
  travel_products ||--o| train_details : ""
  travel_products ||--o| bus_details : ""
  travel_products ||--o| hotel_details : ""
  travel_products ||--o| tour_details : ""
  travel_products ||--o| transfer_details : ""
  travel_products ||--o{ inventory : units
  inventory ||--o{ inventory_history : "append-only"
  travel_products ||--o{ pricing_rules : prices
  cities ||--o{ hotel_details : located
```

## ERD (Phase 4: marketplace)

```mermaid
erDiagram
  agencies ||--o{ partnerships : ""
  suppliers ||--o{ partnerships : ""
  agencies ||--o{ rfqs : creates
  rfqs ||--o{ rfq_offers : receives
  suppliers ||--o{ rfq_offers : makes
  rfq_offers ||--o{ offer_revisions : "append-only history"
  rfq_offers ||--o| price_locks : "on award"
  rfqs |o--o| rfq_offers : awarded_offer_id
  agencies ||--o{ notifications : ""
  suppliers ||--o{ notifications : ""
  notifications ||--o{ notification_deliveries : "sms / email copy"
```

## ERD (Phase 5: bookings)

```mermaid
erDiagram
  agencies ||--o{ bookings : "b2b"
  users ||--o{ bookings : "b2c customer"
  suppliers ||--o{ bookings : fulfils
  price_locks |o--o| bookings : consumed_by
  bookings ||--|{ booking_items : ""
  booking_items }o--o| inventory : holds
  bookings ||--|{ booking_passengers : ""
  bookings ||--|{ booking_events : "append-only"
```

```mermaid
erDiagram
  ledger_accounts ||--o{ journal_lines : ""
  journal_entries ||--|{ journal_lines : "balanced"
  bookings ||--o{ journal_entries : ""
  payments ||--o{ journal_entries : ""
  bookings ||--o{ payments : ""
  bookings ||--o{ refunds : ""
  payments |o--o{ refunds : ""
  suppliers ||--o{ supplier_payouts : ""
  supplier_payouts ||--|| journal_entries : ""
```

## ERD (Phase 7: subscriptions, CRM, support, disputes)

```mermaid
erDiagram
  subscription_plans ||--o{ subscriptions : "plan"
  agencies ||--o{ subscriptions : "tenant"
  suppliers ||--o{ subscriptions : "tenant"
  subscriptions ||--o{ subscription_invoices : bills
  subscription_invoices ||--o{ payments : "gateway pays"
  subscription_invoices |o--o| journal_entries : "posted as"
  agencies ||--o{ crm_customers : owns
  crm_customers ||--o{ crm_contacts : has
  crm_customers ||--o{ crm_activities : logs
  support_tickets ||--o{ support_messages : has
  bookings |o--o{ support_tickets : about
  bookings ||--o{ disputes : disputed
  disputes ||--o{ dispute_evidence : has
  disputes |o--o| journal_entries : "refund posted as"
```

## Data dictionary

| Table                                  | Purpose                                        | Key constraints                                                 | RLS                                          |
| -------------------------------------- | ---------------------------------------------- | --------------------------------------------------------------- | -------------------------------------------- |
| users                                  | Person account                                 | unique mobile (E.164 `+989…` check), unique email, status check | no (app-level: self or platform)             |
| user_identities                        | Verified login identifiers                     | unique (kind, value)                                            | no                                           |
| roles / permissions / role_permissions | RBAC catalog, scope platform\|agency           | unique (scope, code); seeded; app role read-only                | no                                           |
| user_platform_roles                    | Platform operator grants                       | PK (user, role)                                                 | no                                           |
| user_sessions                          | Login sessions; hash of current refresh secret | index (user_id, revoked_at)                                     | no (app-level: own)                          |
| otp_requests                           | Hashed OTP codes, attempts, expiry             | purpose check, attempts ≥ 0                                     | no                                           |
| login_events                           | Login history incl. failures                   | index (user_id, created_at)                                     | no                                           |
| agencies                               | Tenant + legal info + verification status      | unique slug, unique national_id (11 digits), status check       | yes                                          |
| agency_users                           | Membership (one agency role, optional branch)  | unique (agency, user), status check                             | yes (+ own rows)                             |
| agency_branches                        | Branches (one HQ)                              | unique (agency, code)                                           | yes                                          |
| agency_documents                       | Document metadata (file in object storage)     | size ≤ 10 MiB, kind/review checks, unique storage_key           | yes                                          |
| audit_logs                             | Append-only audit trail                        | indexes on agency/actor/target                                  | yes (insert any; read own tenant / platform) |

| provinces / cities | Reference geography; verified IATA codes only | unique city (province, name), unique iata | no (app role read-only) |
| suppliers | Supplier tenant + legal info + status | unique slug, national_id, agency_id; rating 0..500 | yes (+ verified visible) |
| supplier_users | Supplier membership | unique (supplier, user) | yes (+ own rows) |
| supplier_capabilities | Services + booking mode (instant/request) | unique (supplier, service_type) | yes |
| supplier_contracts | Commission (bps), settlement days, validity | commission 0..10000, one active per supplier (service) | yes |
| supplier_documents | Document metadata | size ≤ 10 MiB, kind/review checks | yes |
| provider_connections | Supplier API connection, encrypted credentials | unique (supplier, provider_code), status check | yes |
| travel_products | Catalogue header | unique (id, service_type), status/visibility checks, version | yes (owner, platform, published by visibility) |
| *_details (6 tables) | Service-specific attributes | composite FK (product_id, service_type) + fixed type check | via product |
| inventory | Units per product/unit/date | unique (product, unit, date) nulls not distinct; held+sold≤total | via product |
| inventory_history | Append-only inventory ledger | change_type check | yes; no UPDATE/DELETE grant |
| pricing_rules | Price per pax type/unit/channel/date range | amount ≥ 0 bigint, ISO currency | via product |
| partnerships | Agency↔supplier relationship; commission set by supplier | unique (agency, supplier), status/commission checks, version | yes (either party, platform) |
| rfqs | Agency request for quotation | audience/target, pax > 0, award consistency checks | yes (agency; matching suppliers; platform) |
| rfq_offers | Supplier offer; current terms = latest revision | partial unique: one live per supplier, one accepted per RFQ | yes (both parties); no DELETE grant |
| offer_revisions | Append-only negotiation rounds | unique (offer, round), action/side checks | yes; no UPDATE/DELETE grant |
| price_locks | Negotiated price awaiting a booking (not a reservation) | unique offer, amount > 0 | yes (both parties read, agency writes) |
| notifications | In-app notification for one recipient | exactly one of agency/supplier/user | yes (recipient) |
| notification_deliveries | SMS / e-mail outbox row per notification and channel (Phase 9) | unique (notification, channel); status, attempts, masked recipient | yes (insert by any authenticated request; read/update platform only) |
| bookings | One reservation with one supplier; status, payment_status (separate), totals in minor units | unique reference, unique (created_by, idempotency_key), unique price_lock_id, b2b⇔agency / b2c⇔customer, confirmed ⇒ confirmed_at, version | yes (parties, platform); no DELETE grant |
| booking_items | Snapshot of product, price lines and cancellation rules; held_units on inventory | amount ≥ 0, units ≥ 0 | via booking; no UPDATE/DELETE grant |
| booking_passengers | Passenger with AES-GCM encrypted document; last4 in clear | pax/document type checks | via booking; no UPDATE/DELETE grant |
| booking_events | Append-only status history with actor side | actor_side check | via booking; no UPDATE/DELETE grant |
| ledger_accounts | Platform, agency wallet and supplier payable accounts; credit_limit | unique code, owner/kind/side checks | yes (owner tenant, platform); only credit_limit updatable |
| journal_entries | One balanced posting | unique reference, unique source_key (exactly-once), kind check | yes (platform; parties via own lines); no UPDATE/DELETE grant |
| journal_lines | Debit or credit on one account | exactly one side > 0; deferred triggers: entry balanced, account ≥ floor | same; no UPDATE/DELETE grant |
| payments | Gateway payment attempt (top-up, booking or subscription invoice) | amount > 0, unique (gateway, gateway_ref), unique (created_by, idempotency_key), purpose/target check | yes (payer agency/supplier/user, platform); no DELETE grant |
| subscription_plans | Admin-defined plan (audience, price, period, trial, limits JSON) | unique code; period in (1,3,6,12); trial 0–90; status check | yes (read: any signed-in; write: platform) |
| subscriptions | One tenant's subscription | exactly one of agency/supplier; partial unique live per tenant; status check | yes (own tenant, platform) |
| subscription_invoices | Invoice per subscription period | unique number (sequence), unique (subscription, period_start), total = amount + tax; VAT rate fixed at issue; e-invoice export status | yes (own tenant, platform) |
| crm_customers / crm_contacts / crm_activities | Agency CRM | unique (agency, mobile) partial; national ID encrypted + last4; due/done only on tasks | yes (own agency) |
| support_tickets / support_messages | Tickets from agency, supplier or customer | requester check; status/priority checks; messages append-only | yes (requester, platform; internal notes platform-only in app) |
| disputes / dispute_evidence | Booking disputes and evidence | one active dispute per booking (partial unique); decision consistent with status; evidence append-only | yes (buyer, supplier of the booking, platform) |
| refunds | Refund to wallet or via gateway | unique (booking, reason_key), method/status checks | yes (parties, platform); no DELETE grant |
| supplier_payouts | Record of a real bank transfer to a supplier | unique bank_reference, amount > 0 | yes (supplier, platform); no UPDATE/DELETE grant |

## RLS helper functions

`app_current_user_id()`, `app_current_agency_id()`, `app_current_supplier_id()`, `app_is_platform()` read transaction-local
settings set by the API via `set_config(..., true)`.

## Indexes for search (Phase 10, migration `j0q1ix000009`)

- `pg_trgm` extension; `ix_travel_products_search_trgm` (GIN, `gin_trgm_ops` on `search_text`) for `ILIKE` search.
- `ix_travel_products_public_recent` on `created_at`, partial `WHERE status = 'published' AND visibility = 'public'`, for the public catalogue's default order.
