# Working on this repository

For people and coding agents alike. Read this first, then the standards for what you are touching.

A LangGraph pipeline takes a request through 14 agent stages in tiers 1 to 5: plan, write code, check it with real tools, validate and document. A rejected stage goes to the tier 0 deviation handler, which sends the work back to the stage that must fix it. People approve at gates.

## Commands

```bash
poetry install
poetry run python -m src.demo                      # A whole workflow, offline
npm --prefix web ci && npm --prefix web run build  # The web app
make format                                        # Format, and fix what a tool can fix
make lint                                          # Every check that needs no test run
make test                                          # Every test but the browser's
make e2e                                           # The browser tests
```

## Where things are

| Path | Purpose |
|---|---|
| `src/orchestration/nodes.py` | `PIPELINE`: the stages, their order and their gates |
| `src/orchestration/controller.py` | The LangGraph graph, approval pauses and limits |
| `src/orchestration/factory.py` | Builds the agents and controller for one workflow |
| `src/agents/` | One class per agent, all on `BaseAgent` |
| `src/storage/workspace.py` | The only place that runs tools or resolves generated file paths |
| `src/storage/sandbox.py` | What generated code may touch while a tool runs it |
| `web/` | The web app (React, TypeScript). The API serves its build at `/app/` |
| `src/api/workflow_service.py` | Runs the workflows |
| `src/api/run_archive.py` | Saves runs and brings them back; `src/storage/run_store.py` is the SQLite file |
| `src/api/product.py` | What goes into a pull request; `src/api/github.py` opens it |
| `src/api/run_log.py` | The steps, checks and file versions that the web app shows |
| `src/observability/trace.py` | The log of every model call and tool run |
| `src/auth/dependencies.py` | `require("permission")` for every protected route |
| `src/llm/factory.py` | Provider choice and fallback |
| `benchmarks/` | Fixed tasks, our own checks of the products, and the runner behind `docs/results.md`. Real runs cost money |

## Rules that are easy to break

1. **Gates fail closed.** A missing or unclear verdict is a rejection. A tool's exit code beats the model's opinion.
2. **Model output is untrusted.** Write files and run tools only through `Workspace`.
3. **No fake success.** Never show a status, cost or progress figure that was not measured.
4. **Secrets stay in environment variables.** Never in URLs, logs or tool environments.
5. **Test through the real seam.** HTTP tests use real tokens; graph tests compile the real graph.
6. Commit, push or publish only when the owner asks. Do not commit generated reports.

## Owner's decisions

- **Goal:** a showcase project. Prefer a working path that people can see, and honest documents, over more features.
- **Branches:** pull requests go to `dev` and are squash-merged. Nothing goes to `main` until the [current epic](docs/plan/roadmap.md#current-epic-from-request-to-pull-request) is finished and the owner asks, because `main` publishes a full release.
- **Merging, deleting and bypassing a rule** each need the owner's yes, every time.
- **Do not trust green tests alone.** On 2026-12-25 all 772 tests passed while every `/workflow` route returned 500 and the graph could not compile, because mocks replaced the broken parts. Run the real route, graph, demo or page.
- **This repository is public.** Keep keys, personal details and local paths out of it.

## Standards

- [Engineering](docs/standards/engineering-standards.md)
- [Design principles](docs/standards/design-principles.md)
- [Testing](docs/standards/testing.md)
- [Operations and security](docs/standards/operations-security.md)
- [Agent workflow](docs/standards/agent-workflow.md)

Decisions are in [docs/architecture/adr/](docs/architecture/adr/), known gaps in the [roadmap](docs/plan/roadmap.md).
