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

## RLS helper functions

`app_current_user_id()`, `app_current_agency_id()`, `app_is_platform()` read transaction-local
settings set by the API via `set_config(..., true)`.
