# Testing

| Layer                                                                               | Tool                                                          | Command                                         | Release run (2026-12-10)                                            |
| ----------------------------------------------------------------------------------- | ------------------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------------------- |
| API unit + integration (incl. RLS, security, finance invariants, provider adapters) | pytest against real PostgreSQL + Redis                        | `make test-api`                                 | 195 passed                                                          |
| Frontend unit / component (RTL, forms, navigation)                                  | Vitest + Testing Library                                      | `pnpm -r test`                                  | 54 passed (contracts 4, shared 13, ui 8, admin 2, web 5, agency 22) |
| End to end                                                                          | Playwright (desktop + mobile)                                 | `cd apps/<app> && npx playwright test`          | web 16, agency 8, admin 2 passed                                    |
| Migrations                                                                          | Alembic                                                       | base → head → base → head, then `alembic check` | clean (CI step)                                                     |
| Load                                                                                | `tests/load/loadtest.py`                                      | see below                                       | see below                                                           |
| Static                                                                              | ruff (incl. bandit rules), mypy strict, ESLint, tsc, Prettier | `make lint typecheck`                           | clean                                                               |
| Dependencies                                                                        | pip-audit, pnpm audit                                         | CI                                              | no known vulnerabilities                                            |

The pytest suite truncates the database it runs on; point it at a test database
(`DATABASE_URL`) and never at staging or production.

E2E tests that sign in read the development OTP from the API log (`E2E_API_LOG`, default
`/tmp/api.log`), which only exists with `SMS_PROVIDER=console`.

## Load and concurrency tests

`tests/load/loadtest.py` (httpx + asyncio, no extra tooling):

```bash
python tests/load/loadtest.py search --base http://localhost:8000 --concurrency 32 --seconds 20
python tests/load/loadtest.py booking --base http://localhost:8000 --token … --agency … \
  --product … --date 2027-01-09 --requests 60
```

Release run on the development container (API with 4 workers, PostgreSQL and Redis on the same
small VM; 5,000 published products):

| Scenario                                              | Result                                                                                                              |
| ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Public catalogue / reference search, 32 clients, 20 s | 4,362 requests, 216 req/s, p50 80 ms, p95 400 ms, p99 507 ms, 0 errors (before the fix below: 90 req/s, p95 804 ms) |
| 60 simultaneous bookings for the last 3 units         | 3 confirmed, 57 refused with 409, inventory sold = total, no oversell; p95 1.46 s                                   |

Query review findings and fixes:

- Catalogue pages loaded each product's details and supplier one by one (N+1, ~2 ms per row
  under RLS). Fixed with one query per detail table per page (about 40 fewer queries per page);
  a warm 20-item page went from ~47 ms to ~20 ms.
- Added `ix_travel_products_public_recent` (partial, newest public products) and a pg_trgm GIN
  index on `search_text` for the `LIKE '%q%'` search, so both stay index-backed as the catalogue
  grows. With 5,000 rows every catalogue query plan executes in about 2 ms.

Numbers on production hardware will differ; repeat the run on staging before launch and size
`API_WORKERS` from it.
