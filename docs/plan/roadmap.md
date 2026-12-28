# Roadmap

The state of the project: it runs whole workflows for small Python tools with Google Gemini. It is an alpha, and is not ready for production.

## Current epic: from request to pull request

Someone describes a feature, watches the agents build it, reviews the changes and gets a GitHub pull request. All of it lands on `dev` first.

1. **New web app** in React and TypeScript, in place of Chainlit: live pipeline, code viewer, side-by-side changes, and approval or sending back with comments. **Built** in `web/`. Chainlit stays until the owner decides to remove it.
2. **Sandbox** for generated code. **Built** ([ADR-0005](../architecture/adr/0005-sandbox-for-generated-code.md)).
3. **Saved workflows** that survive a restart. **Built** with SQLite instead of PostgreSQL ([ADR-0006](../architecture/adr/0006-saved-runs-in-sqlite.md)).
4. **A GitHub pull request** with the finished code. **Built** ([ADR-0007](../architecture/adr/0007-pull-requests-by-the-app.md)), but not yet used with a real repository.
5. **Published results** for a fixed set of tasks on several real models: success rate, cost and time. **Built** ([results](../results.md)).

## Next

1. Open the first real pull request.
2. Measure tasks that the agents were not improved on. The [results](../results.md) come from the same three tasks twice.

## Debt register

| ID | Gap | Why it matters |
|---|---|---|
| D-01 | The sandbox does not limit the total disk space, or changes to the permissions of files that belong to the service's user | A hostile reply could fill the disk or disturb the service, but not read its files or connect |
| D-02 | `CheckpointManager` and `checkpoint_repository.py` for PostgreSQL do not work, and nothing uses them since ADR-0006 | Dead code; remove it when the owner agrees |
| D-03 | The schema is defined in `scripts/init_db.sql`, `migrations/` and the repository's SQL, and they disagree | The database layer cannot work as written |
| D-04 | `DeviationHandler._check_circular_routing` compares an agent name with a node name, so it never matches | Only the rejection limit stops a loop |
| D-05 | Nothing uses the commit agent since ADR-0007 | Dead code; remove it when the owner agrees |
| D-06 | `POST /auth/login` knows one user, from the settings | More people need a user store or an identity provider |
| D-07 | Most Prometheus metrics are defined but never recorded, and dependency health checks report healthy in the test environment | Dashboards show gaps |
| D-08 | `ENABLE_*` feature flags and `TOTAL_BUDGET_TOKENS` are read by nothing | Setting them has no effect |
| D-09 | `infrastructure_setup.py`, `observability.py`, `budget_guard.py` and `deviation_handler.py` are over 450 lines | Mostly prompt text; move it to files |
| D-10 | `tests/unit/test_chainlit_app_extended.py` checks only values it creates itself | It adds to the count, not to confidence |
| D-13 | Nothing deletes old runs, their files or their logs | The disk fills slowly |
| D-12 | `langgraph.json` points to a missing `agent.py` | LangGraph Studio cannot start |
