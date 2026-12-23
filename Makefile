.DEFAULT_GOAL := help
.PHONY: help setup up down demo run days reconcile test test-fast diagrams check format audit

help: ## Show this list
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup: ## Install tools and create .env with new secrets
	uv sync
	uv run bank init-env

up: ## Start PostgreSQL, the API and the worker in Docker
	docker compose up --build --detach --wait

down: ## Stop the containers and keep the data
	docker compose down

demo: ## Load 90 days of sample activity
	docker compose run --rm api seed-demo

run: ## Run the API on this machine (needs PostgreSQL)
	uv run bank serve

days: ## Accrue and pay interest for finished days
	docker compose run --rm api run-days

reconcile: ## Check the books
	docker compose run --rm api reconcile

test: ## Run every test (set BANK_TEST_DATABASE_URL)
	uv run pytest --cov

test-fast: ## Run the tests that need no database
	uv run pytest tests/unit tests/property

diagrams: ## Draw the pictures in docs/diagrams again
	uv run python scripts/build_diagrams.py

check: ## Lint, format check, type check and diagram check
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run python scripts/build_diagrams.py --check

format: ## Format the code
	uv run ruff check --fix .
	uv run ruff format .

audit: ## Look for known vulnerabilities in dependencies
	uv export --frozen --no-dev --no-emit-project --output-file /tmp/requirements.txt --quiet
	uv run pip-audit --requirement /tmp/requirements.txt --disable-pip
