# Copilot Instructions — Multi-Tier Agent Ecosystem

Read [AGENTS.md](../AGENTS.md) first. The rules live in `docs/standards/`; this file only adds an overview.

## Project Overview

A LangGraph-native multi-agent system for automated software development lifecycle (SDLC). Agents are organized in a 6-tier hierarchy, coordinated by a central orchestration layer, with in-memory workflow state (PostgreSQL persistence is planned) and Chainlit as the conversational UI.

## Commands

```bash
# Install dependencies and pre-commit hooks
make setup

# Run all tests with coverage
make test
# Equivalent: poetry run pytest tests/ --cov=src

# Run a single test file
poetry run pytest tests/unit/test_base_agent.py -v

# Run a single test by name
poetry run pytest tests/unit/test_base_agent.py::test_agent_initialization -v

# Run tests matching a pattern
poetry run pytest -k "test_budget" -v

# Run by marker
poetry run pytest -m unit -v
poetry run pytest -m "not slow" -v

# Lint (check only)
make lint
# Individual tools:
poetry run black --check .
poetry run ruff check .
poetry run mypy

# Auto-format
make format

# Security scan (outputs bandit-report.json)
make security-scan

# Start FastAPI server
make run   # http://localhost:8000

# Start Chainlit UI
poetry run chainlit run src/chainlit_app/app.py
```

## Architecture

### 6-Tier Agent Hierarchy

All agents inherit from `src/agents/base_agent.py::BaseAgent` (abstract). The template method pattern enforces this execution flow: reserve budget → `_build_prompt()` → call LLM → `_parse_output()` → record usage → update state.

| Tier | Role | Key Agents |
|------|------|-----------|
| 0 | Escalation / error recovery | `DeviationHandler` |
| 1 | Strategy & architecture | `SolutionArchitect`, `RequirementsStrategy`, `StrategyValidator` |
| 2 | Planning & infrastructure | `ImplementationPlanner`, `InfrastructureSetup`, `DependencyResolver` |
| 3 | Development | `SoftwareEngineer`, `QualityEngineer`, `StaticAnalysis` |
| 4 | Validation | `SecurityValidator`, `ProductValidator` |
| 5 | Deployment | `Documentation`, `CommitAgent`, `Deployment` |

### Key Source Directories

- `src/orchestration/` — LangGraph state machine, `WorkflowState`, `BudgetGuard`, checkpoint manager
- `src/agents/` — One subdirectory per tier; `base_agent.py` at root
- `src/llm/` — Abstract `BaseLLMClient`; concrete implementations for OpenRouter and Google Gemini
- `src/storage/` — `CheckpointRepository` (PostgreSQL) and `ArtifactRepository` (MinIO)
- `src/api/` — FastAPI routers
- `src/auth/` — JWT authentication
- `src/observability/` — structlog + Prometheus metrics
- `src/chainlit_app/` — Chainlit conversational UI (separate entry point from FastAPI)

### Infrastructure (docker-compose.yml)

PostgreSQL 16, Redis 7, MinIO, Prometheus, Grafana. No service is needed for the tests: they use fakes.

## Key Conventions

### Python Version
Strictly Python 3.12.x (`>=3.12,<3.13`). This is a hard constraint driven by LangGraph compatibility.

### Type Annotations
MyPy is set to `strict = true`. All public functions in `src/` must be fully annotated. `Any` is allowed only when necessary. Test files are exempt from return-type annotations but not from incomplete defs.

### Async-first
All I/O — database, LLM calls, file operations — must be `async`/`await`. Use `aiofiles` for file I/O.

### Ruff rule set
Ruff enforces annotations (`ANN`), security (`S`), datetime-tz (`DTZ`), pathlib (`PTH`), and no bare `print` (`T20`). In test files, `assert`, hardcoded passwords (fake keys), unused fixtures, and top-of-file imports are all permitted. `__init__.py` files may have unused imports (`F401`).

### Isort / import order
`src` is `known-first-party`. Import sections: future → stdlib → third-party → first-party → local. Two blank lines after imports.

### Commit messages
Commitizen is configured. Commits must follow Conventional Commits format (`feat:`, `fix:`, `chore:`, etc.). The `pr-title-validator` workflow enforces this on PRs.

### Coverage
Minimum 70% branch coverage enforced by `pytest-cov`. `@abstractmethod`, `pass`, `...`, `TYPE_CHECKING` blocks, and `__repr__` are excluded.

### LLM Providers
Google Gemini is the primary provider, with no fallback by default; OpenRouter is optional. Both are accessed through the `BaseLLMClient` abstraction in `src/llm/`. Never call LLM providers directly in agent code.

### Settings
All configuration is managed via `src/config.py::Settings` (pydantic-settings). Never read environment variables directly with `os.environ`; inject `Settings` through constructors.

### Testing
- Unit tests mock LLM clients and database dependencies.
- `tests/conftest.py` sets all required environment variables (fake API keys, secrets) for the test environment.
- Async tests use `pytest-asyncio`.
- Prefer real objects and the scripted agents in `tests/mocks/scripted_agents.py` to mocks.
