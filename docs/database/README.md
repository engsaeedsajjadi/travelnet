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

## RLS helper functions

`app_current_user_id()`, `app_current_agency_id()`, `app_current_supplier_id()`, `app_is_platform()` read transaction-local
settings set by the API via `set_config(..., true)`.
