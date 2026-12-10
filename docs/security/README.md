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
| XSS              | React output encoding; no token in JS; CSP `default-src 'none'` on API responses; CSP on all three Next.js apps (`'self'` only, see below)           | manual header check                 |
| Headers          | nosniff, frame DENY, referrer policy, permissions policy (API, Next, Nginx); HSTS + HTTP→HTTPS in the production Nginx template                      | test_health, CI staging boot        |
| Input validation | Pydantic v2 strict schemas; Zod on forms; Iranian mobile normalisation                                                                               | test_locale, vitest                 |
| Rate limiting    | Redis fixed-window (auth), Nginx `limit_req` (all traffic, stricter on auth)                                                                         | test_auth                           |
| Secrets          | env only; production refuses dev/placeholder secrets and sandbox SMS                                                                                 | test_config                         |
| Logging          | structlog JSON with redaction of password/code/token keys                                                                                            | —                                   |
| Backups          | pg_dump custom format, AES-256 (PBKDF2 600k) encrypted, checksum; restore drill done                                                                 | scripts/                            |

Additional controls added in later phases: encrypted supplier credentials (AES-256-GCM, AAD
bound), file uploads validated by content type and size and served only after a permission
check (test_document_upload_validation_and_isolation), payment amounts verified server-side
with tamper tests, idempotency keys on every money and booking operation, append-only
conversations and evidence, platform-only notification outbox, Sentry-compatible error
reporting without personal data.

## Release security review (Phase 10, 2026-12-10)

| Check                                   | Result                                                                                                                                                     |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Anonymous access to every API operation | 246 operations called without credentials: all refuse (401/403/404/405/422) except the public list (`test_security.py`)                                    |
| Tenant isolation, IDOR, escalation      | More than 40 dedicated tests (cross-tenant API + raw SQL under RLS, foreign ids, role escalation, header spoofing) pass                                    |
| Financial abuse                         | duplicate payments, replayed callbacks, amount tampering, concurrent wallet spends, overselling: tests pass                                                |
| Python dependencies                     | `pip-audit`: no known vulnerabilities (CI step)                                                                                                            |
| JavaScript dependencies                 | `pnpm audit --prod`: no known vulnerabilities (CI step, fails on high)                                                                                     |
| Secrets in the repository               | `detect-secrets` over all tracked files and a history grep for key formats: only documented dev/CI placeholders and test fixtures; production refuses them |
| Static analysis                         | ruff with the bandit (`S`) rule set, mypy strict, ESLint: clean                                                                                            |
| Security headers                        | API, Next.js apps and Nginx checked; CSP added to the Next.js apps in this phase                                                                           |

CSP on the Next.js apps: `default-src 'self'`, no third-party origins, `frame-ancestors 'none'`,
`object-src 'none'`, `form-action 'self'`. `script-src` still needs `'unsafe-inline'` for the
Next.js bootstrap scripts; moving to per-request nonces (middleware + dynamic rendering) is a
known follow-up.

## Known gaps

- Nonce-based CSP for the Next.js apps (above).
- No WAF or bot protection beyond Nginx rate limits; add one at the hosting provider.
- `CREDENTIALS_KEK` rotation needs a re-encryption job.
- External penetration test and legal/privacy review before commercial launch (BLOCKERS B-07).
