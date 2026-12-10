# Architecture

```mermaid
flowchart LR
  subgraph Browser
    W[Public site] --- A[Agency panel] --- M[Admin console]
  end
  W & A & M -->|same-origin /bff/*\nhttpOnly SameSite=Strict cookies| N[Nginx]
  N --> NW[Next.js web] & NA[Next.js agency] & NM[Next.js admin]
  NW & NA & NM -->|Bearer token, server-side only| API[FastAPI /api/v1]
  API -->|travelnet_app role, RLS enforced| PG[(PostgreSQL 16)]
  API --> R[(Redis: rate limits, cache)]
  API -.->|adapters, sandbox only today| EXT[SMS / Payment / Travel providers]
  P[Prometheus] -.-> API
```

## Request lifecycle (API)

1. `RequestContextMiddleware`: request id, access log, metrics, security headers.
2. `get_principal`: verifies JWT, loads the session row (revocation is immediate), loads user and platform roles; sets `app.user_id`.
3. `get_tenant` (agency endpoints): resolves the caller's **active membership** (optionally selected by `X-Agency-ID`), rejects suspended agencies, sets `app.agency_id`.
   `require_platform` (admin endpoints): requires permission + MFA-verified session, sets `app.is_platform`.
4. Service layer performs business rules and writes audit records in the same transaction.
5. `get_db` commits on success, rolls back on any exception. The `after_begin` hook re-applies the RLS context to every new transaction.

## Frontend security model (BFF)

Each Next.js app exposes `/bff/auth/*` (login/logout) and `/bff/api/v1/*` (proxy). Tokens are
stored only in httpOnly cookies; browser JS never sees them. Mutations require a same-origin
`Origin` header; cookies are `SameSite=Strict`. The proxy refreshes the access token once on 401.
Each app runs on its own origin so cookies are not shared between public, agency and admin apps.

## Module map (backend)

| Module                                                                         | Tables                                                                                                                       | Status                 |
| ------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------- | ---------------------- |
| identity                                                                       | users, user_identities, roles, permissions, role_permissions, user_platform_roles, user_sessions, otp_requests, login_events | done                   |
| agencies                                                                       | agencies, agency_users, agency_branches, agency_documents                                                                    | done (uploads pending) |
| system                                                                         | audit_logs                                                                                                                   | done                   |
| suppliers, catalog, marketplace, booking, finance, subscriptions, crm, support | —                                                                                                                            | Phases 3–7             |
