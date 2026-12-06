# FORGE AI. Needs: uv, Node 22, and Docker/OrbStack or scripts/local-infra.sh.
SHELL := /bin/bash
API := apps/api
MOBILE := apps/mobile
CLIENT := packages/api-client
UV := cd $(API) && uv run

.PHONY: help install infra infra-local infra-local-down dev api worker mobile test lint format \
        typecheck migrate migrate-check openapi client seed check clean

help:
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

install: ## Install API, mobile and client dependencies
	uv sync --project $(API)
	npm --prefix $(MOBILE) install
	npm --prefix $(CLIENT) install

infra: ## Start Postgres, Redis and MinIO and wait until healthy
	docker compose up -d --wait

infra-local: ## The same services without Docker (ADR 0010). First time: scripts/local-infra.sh install
	scripts/local-infra.sh up

infra-local-down: ## Stop the Docker-free services (data is kept)
	scripts/local-infra.sh down

dev: install infra migrate ## Bring everything up from a clean clone, then run the API
	$(UV) uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

api: ## Run the API only (expects the services to be running)
	$(UV) uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

worker: ## Run background jobs: data export and the daily account purge
	$(UV) celery -A app.workers.celery_app worker --beat --loglevel=INFO

mobile: ## Run the app in the iOS simulator
	npm --prefix $(MOBILE) run ios

test: ## API tests (need Postgres, Redis, MinIO) with a coverage floor on domain/, then app tests
	$(UV) pytest -W error --cov=app --cov-report=term-missing
	$(UV) pytest -W error -q --cov=app/domain --cov-fail-under=90 --cov-report= tests
	npm --prefix $(MOBILE) test

lint: ## Lint and type-check everything
	$(UV) ruff check .
	$(UV) ruff format --check .
	$(UV) mypy app tests scripts
	npm --prefix $(MOBILE) run lint
	npm --prefix $(MOBILE) run typecheck

format: ## Auto-format the API
	$(UV) ruff format .
	$(UV) ruff check . --fix

migrate: ## Apply migrations
	$(UV) alembic upgrade head

TEST_DB := postgresql+psycopg://forge:forge@localhost:5432/forge_test

migrate-check: ## Upgrade, downgrade to base, upgrade again, on the test database
	cd $(API) && FORGE_DATABASE_URL=$(TEST_DB) uv run alembic upgrade head
	cd $(API) && FORGE_DATABASE_URL=$(TEST_DB) uv run alembic downgrade base
	cd $(API) && FORGE_DATABASE_URL=$(TEST_DB) uv run alembic upgrade head
	cd $(API) && FORGE_DATABASE_URL=$(TEST_DB) uv run alembic check

openapi: ## Regenerate docs/openapi.json from the app
	cd $(API) && PYTHONPATH=. uv run python scripts/export_openapi.py

client: openapi ## Regenerate the TypeScript client from OpenAPI
	npm --prefix $(CLIENT) run generate

seed: ## Load the original draft exercise catalogue (safe to repeat)
	$(UV) python -m app.seed

check: lint test ## What CI runs, minus the migration check
	cd $(API) && PYTHONPATH=. uv run python scripts/export_openapi.py --check

clean: ## Stop infrastructure and remove its volumes
	docker compose down -v
