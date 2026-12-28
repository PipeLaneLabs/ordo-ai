# The commands of this project. "make" lists them.

.DEFAULT_GOAL := help
.PHONY: help setup run demo test e2e lint format

help: ## List the commands
	@grep -E '^[a-z0-9]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 10

setup: ## Install everything, with the Git hooks
	poetry install
	poetry run pre-commit install --hook-type pre-commit --hook-type commit-msg
	npm --prefix web ci

run: ## Build the web app and start the server on http://localhost:8000
	npm --prefix web run build
	poetry run uvicorn src.main:app --port 8000 --reload

demo: ## Run a whole workflow offline, without a key
	poetry run python -m src.demo

test: ## Run every test except the browser tests, and measure coverage
	poetry run pytest --cov
	npm --prefix web test

e2e: ## Use the built app in a real browser
	npm --prefix web run build
	npm --prefix web run e2e

lint: ## Every check that needs no test run
	poetry run black --check .
	poetry run ruff check .
	poetry run mypy
	poetry run vulture
	poetry run deptry .
	npm --prefix web run lint

format: ## Format the code and fix what a tool can fix
	poetry run black .
	poetry run ruff check --fix .
	npm --prefix web run format
