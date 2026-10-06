# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.

PY      := .venv/bin
OWNER   := postgresql+psycopg://atlas_owner:atlas_owner_local@localhost:5434/atlas
export ATLAS_MIGRATION_DATABASE_URL ?= $(OWNER)

.PHONY: setup db migrate seed seed-demo api worker web dev test test-unit lint typecheck check api-client restore-test

setup:            ## Create the Python venv and install web dependencies
	python3.11 -m venv .venv
	$(PY)/pip install -q --upgrade pip setuptools
	$(PY)/pip install -q -e packages/atlas_core -e apps/api -r requirements-dev.txt
	cd apps/web && npm install
	test -f .env || cp .env.example .env

db:               ## Start PostGIS and wait until it is ready
	docker compose up -d db
	until docker compose exec -T db pg_isready -U atlas_owner -d atlas >/dev/null 2>&1; do sleep 1; done

migrate: db       ## Apply database migrations (as the owner role)
	cd apps/api && ../../$(PY)/alembic upgrade head

seed: migrate     ## Reference data and Natural Earth geography (downloads once into .cache/)
	$(PY)/atlas seed reference
	$(PY)/atlas seed geography
	$(PY)/atlas seed facilities

seed-demo: seed   ## Plus the labelled DEMO facilities (runs fully offline after the first seed)
	$(PY)/atlas seed demo

api: migrate      ## Run the API on :8100
	$(PY)/uvicorn --factory atlas_api.main:app --port 8100

worker: migrate   ## Scheduled pipelines, alerts, news watches and publishing (Ctrl-C stops it)
	$(PY)/atlas worker

web:              ## Run the web app on :3100
	cd apps/web && npm run dev

dev: migrate      ## API and web together (Ctrl-C stops both)
	$(PY)/uvicorn --factory atlas_api.main:app --port 8100 & cd apps/web && npm run dev; kill %1

test: db          ## All tiers: unit, gates and PostGIS integration (ADR-0005)
	$(PY)/pytest

test-unit:        ## Offline tier only
	$(PY)/pytest tests/unit tests/gates

lint:
	$(PY)/ruff check . && $(PY)/ruff format --check .
	cd apps/web && npx eslint .

typecheck:
	$(PY)/mypy
	cd apps/web && npx tsc --noEmit

check: lint typecheck test   ## The definition-of-done gate
	cd apps/web && npm run build

api-client:       ## Regenerate the typed web client from the API schema
	$(PY)/python -m atlas_api.openapi > apps/web/openapi.json
	cd apps/web && npx openapi-typescript openapi.json -o src/lib/api-schema.d.ts

restore-test:     ## Back up the database, restore it into a scratch database and verify the copy
	./scripts/backup_restore_test.sh
