# Contributing

1. Read `docs/IMPLEMENTATION_PLAN.md`, `docs/DECISIONS.md` and the first unchecked item in
   `docs/PROGRESS.md`.
2. Every schema change is an Alembic migration (`uv run alembic revision --autogenerate`),
   reviewed by hand. New tenant-owned tables MUST get RLS policies in the same migration and a
   cross-tenant test in `apps/api/tests/test_tenancy.py`.
3. Money is integer minor units + currency. Never floats.
4. Never trust `agency_id` from the client; use `require_agency(...)` / `get_tenant`.
5. After API changes run `make contracts` and commit `packages/contracts/openapi.json` and
   `src/schema.d.ts` (CI fails on drift).
6. `make check` must pass. A feature is complete only when it meets the Definition of Done in
   the implementation plan (schema, migration, logic, API docs, UI, authz, validation, errors,
   tests, docs).
7. Never commit `.env`, keys or real credentials. External integrations stay behind adapters
   with sandbox implementations until contracts and credentials exist.
