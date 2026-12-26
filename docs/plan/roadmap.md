# Roadmap

The state of the project: it runs a whole workflow with real tools and a scripted model. It is an alpha, and is not ready for production.

## Current epic: from request to pull request

Someone describes a feature, watches the agents build it, reviews the changes and gets a GitHub pull request. All of it lands on `dev` first.

1. **New web app** in React and TypeScript, in place of Chainlit: live pipeline, code viewer, side-by-side changes, and approval or sending back with comments. It starts with a clickable design for the owner to review.
2. **Sandbox** for generated code (D-01).
3. **Saved workflows** in PostgreSQL that survive a restart (D-02, D-03).
4. **A GitHub pull request** with the finished code (D-05).
5. **Published results** for a fixed set of tasks on several real models: success rate, cost and time.

## Next

1. Run a workflow against a live model, and record its cost, duration and failure modes.
2. Run generated code in a sandbox (D-01).
3. Make workflows survive a restart (D-02).

## Debt register

| ID | Gap | Why it matters |
|---|---|---|
| D-01 | Generated tests run as the service's own user, without a sandbox | A hostile reply could read files or use the network |
| D-02 | No durable checkpoints. `CheckpointManager` lacks `aget_tuple` and `aput_writes` and hides errors; `rollback_state` awaits a generator | A restart loses workflows; only one worker is possible |
| D-03 | The schema is defined in `scripts/init_db.sql`, `migrations/` and the repository's SQL, and they disagree | The database layer cannot work as written |
| D-04 | `DeviationHandler._check_circular_routing` compares an agent name with a node name, so it never matches | Only the rejection limit stops a loop |
| D-05 | The commit agent exists but is not in the graph | It needs its own approval design first |
| D-06 | No endpoint issues tokens; create them with `JWTAuthService` | Needs a user store or an identity provider |
| D-07 | Most Prometheus metrics are defined but never recorded, and dependency health checks report healthy in the test environment | Dashboards show gaps |
| D-08 | `ENABLE_*` feature flags and `TOTAL_BUDGET_TOKENS` are read by nothing | Setting them has no effect |
| D-09 | `infrastructure_setup.py`, `observability.py`, `budget_guard.py` and `deviation_handler.py` are over 450 lines | Mostly prompt text; move it to files |
| D-10 | `tests/unit/test_chainlit_app_extended.py` checks only values it creates itself | It adds to the count, not to confidence |
| D-12 | `langgraph.json` points to a missing `agent.py` | LangGraph Studio cannot start |
