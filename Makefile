# TravelNet developer entry points. Requires: Node 22 + pnpm 10, Python 3.12+ + uv,
# PostgreSQL 16 and Redis 7 (local or `make services`).
.PHONY: bootstrap services db-roles migrate api dev lint typecheck test test-api test-web e2e build check contracts docker-up docker-down

bootstrap:
	pnpm install
	cd apps/api && uv sync

services:            ## Postgres + Redis only, via Docker
	docker compose up -d postgres redis

db-roles:            ## Local (non-Docker) Postgres: create roles + databases
	sudo -u postgres psql -f scripts/dev-db-roles.sql
	sudo -u postgres psql -c "CREATE DATABASE travelnet OWNER travelnet_owner" || true
	sudo -u postgres psql -c "CREATE DATABASE travelnet_test OWNER travelnet_owner" || true

migrate:
	cd apps/api && uv run alembic upgrade head

api:
	cd apps/api && uv run uvicorn app.main:app --reload --port 8000

dev:
	pnpm dev

lint:
	cd apps/api && uv run ruff check . && uv run ruff format --check .
	pnpm format:check
	pnpm -r lint

typecheck:
	cd apps/api && uv run mypy app
	pnpm -r typecheck

test-api:
	cd apps/api && uv run pytest --cov=app --cov-report=term-missing:skip-covered

test-web:
	pnpm -r test

test: test-api test-web

e2e:                 ## requires `pnpm build` and the apps running (pnpm -r --parallel start)
	pnpm -r --parallel --filter './apps/*' test:e2e

build:
	pnpm -r build

contracts:           ## regenerate OpenAPI + TS types after API changes
	pnpm contracts:generate

check: lint typecheck test build

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
