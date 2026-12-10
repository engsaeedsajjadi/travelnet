# API

OpenAPI: `GET /api/v1/openapi.json` (Swagger UI at `/docs` outside production). Checked-in copy:
`packages/contracts/openapi.json`; TypeScript types: `packages/contracts/src/schema.d.ts`.

Conventions: JSON; error envelope `{"error": {code, message, details, request_id}}`;
`X-Request-ID` on every response; list endpoints `?page=&page_size=` → `{items,total,page,page_size}`;
agency endpoints take optional `X-Agency-ID` to select among the caller's memberships (verified
server-side).

| Group     | Endpoints                                                                                                                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| /auth     | POST otp/request, otp/verify, password/login, refresh, logout, mfa/setup, mfa/enable, mfa/verify; GET sessions; DELETE sessions/{id}                                            |
| /users    | GET/PATCH me; POST me/password; GET me/login-history                                                                                                                            |
| /agencies | POST (register); GET mine; GET/PATCH current; POST current/resubmit; GET/POST current/members; PATCH current/members/{id}; GET current/audit-logs                               |
| /branches | GET, POST, GET/{id}, PATCH/{id}                                                                                                                                                 |
| /admin    | GET users, users/{id}; POST users/{id}/suspend, reactivate, platform-roles; GET agencies, agencies/{id}; POST agencies/{id}/verify, reject, suspend, reactivate; GET audit-logs |

Remaining groups from the spec (/suppliers, /products, /inventory, /search, /marketplace, /rfqs,
/offers, /bookings, /passengers, /payments, /refunds, /finance, /commissions, /settlements,
/subscriptions, /customers, /support, /disputes, /notifications, /integrations) arrive in Phases 3–9.
