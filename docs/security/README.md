# Security

| Control          | Implementation                                                                                                                                       | Test                                |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------- |
| Password hashing | Argon2id (argon2-cffi defaults); dummy hash on unknown users for timing parity                                                                       | test_auth                           |
| OTP              | 6 digits, HMAC-SHA256 with server pepper, 120 s TTL, 5 attempts, single use, previous codes invalidated, per-mobile + per-IP rate limits             | test_auth                           |
| Sessions         | 15 min JWT access token bound to a session row (revocation is immediate); opaque refresh token rotated on every use; reuse → session revoked         | test_auth                           |
| MFA              | TOTP; all `/admin/*` require platform permission **and** MFA-verified session                                                                        | test_admin                          |
| RBAC             | permission catalog; agency role grants limited to the grantor's own permissions; owner-only owner grants; last-owner invariant; no self-modification | test_tenancy                        |
| Tenant isolation | membership-derived context; PostgreSQL FORCE RLS with non-owner, non-BYPASSRLS runtime role; services also filter explicitly                         | test_tenancy (API + raw SQL)        |
| IDOR             | foreign branch/member/session ids return 404                                                                                                         | test_tenancy, test_auth             |
| Audit            | append-only (`UPDATE/DELETE` revoked from runtime role); security and admin decisions with reason                                                    | test_tenancy, test_admin            |
| CSRF             | httpOnly SameSite=Strict cookies + Origin check in BFF                                                                                               | contracts/bff.test.ts, manual smoke |
| XSS              | React output encoding; no token in JS; CSP `default-src 'none'` on API responses                                                                     | —                                   |
| Headers          | nosniff, frame DENY, referrer policy, permissions policy (API, Next, Nginx)                                                                          | test_health                         |
| Input validation | Pydantic v2 strict schemas; Zod on forms; Iranian mobile normalisation                                                                               | test_locale, vitest                 |
| Rate limiting    | Redis fixed-window (auth), Nginx `limit_req` (all traffic, stricter on auth)                                                                         | test_auth                           |
| Secrets          | env only; production refuses dev/placeholder secrets and sandbox SMS                                                                                 | test_config                         |
| Logging          | structlog JSON with redaction of password/code/token keys                                                                                            | —                                   |
| Backups          | pg_dump custom format, AES-256 (PBKDF2 600k) encrypted, checksum; restore drill done                                                                 | scripts/                            |

Known gaps (tracked in PROGRESS): file-upload validation (with object storage), Sentry wiring,
CSP for Next.js pages (needs nonce strategy), WAF/TLS config at deployment.
