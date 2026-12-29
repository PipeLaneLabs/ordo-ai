# Engineering standards

These bind all code, tests, configuration and documentation here, whoever writes them. CI checks what a tool can check; review covers the rest. Change a rule only in a reviewed commit that says why.

## 1. Correctness

- **Validate at boundaries.** HTTP bodies, settings, model output and file paths are checked where they enter, and bad input raises a specific error from `src/exceptions.py`.
- **Never swallow an error.** Catch the narrowest type. Handle it, or log it with context and re-raise. `except Exception` is allowed only at a task or message boundary, where the comment says so and the failure is recorded.
- **Gates fail closed.** Anything other than a clear approval is a rejection. This covers a missing report, invalid JSON, and a tool that is missing or timed out.
- **No fake success.** Status, progress, cost and health come from a measurement. If something is unknown, say so.
- **Network calls have a timeout and bounded retries** with backoff. Use `BaseLLMClient._retry_with_backoff` for model calls.
- **I/O is async.** Do not block the event loop.

## 2. Code style

| Rule | Checked by |
|---|---|
| Black, 88 columns | CI |
| Ruff, with the rule set in `pyproject.toml` | CI |
| mypy strict, over all Python code | CI |
| No unused code (Vulture) or packages (deptry) | CI |
| Spelling (codespell) | CI |
| Valid and safe workflows (actionlint, zizmor) | CI |
| No known holes in packages (pip-audit, npm audit) | CI |
| Python 3.12 only | Poetry |
| Google-style docstrings on public modules, classes and functions | Review |
| One purpose per file; aim for under about 450 lines | Review |
| Complexity at most 10 | CI |
| Functions under about 50 lines | Review |

- Names say what a thing does and carry units (`timeout_seconds`, `cost_usd`).
- Comments give the reason, not a description of the next line.
- Every `noqa` and `type: ignore` names its rule. Add the reason if it is not obvious.
- No commented-out code, and no TODO without an entry in the [roadmap](../plan/roadmap.md).

### The web app

| Rule | Checked by |
|---|---|
| Prettier, 100 columns | CI |
| Oxlint without warnings: correctness, React, accessibility | CI |
| TypeScript strict | CI |
| One component per purpose, with a sentence that says what it is for | Review |

- A lint rule is switched off for one line only, with the reason.
- Only `api.ts` talks to the server. Components get a `Source`, so tests and recordings need no network.
- Use real buttons, labels and headings. Everything works with a keyboard and at 390 pixels wide.
- Text from a model is untrusted: it may not load or run anything.

## 3. Structure

- Inject collaborators through constructors: LLM client, budget guard, settings, workspace. A class does not create its own.
- Read configuration only through `src/config.py`.
- Agents do not import each other. They share data through `WorkflowState` and workspace files.
- The routes in `src/api` hold no workflow logic. They call `WorkflowService`.
- To add a stage, write an agent, add an entry to `PIPELINE`, and register it in `src/orchestration/factory.py`.

## 4. Git and pull requests

- Branches flow from `dev` to `main` ([branch rules](../BRANCH_PROTECTION_SETUP.md)). Work on `feat/`, `fix/`, `chore/` or `docs/` branches.
- Use [Conventional Commits](https://www.conventionalcommits.org/). Make one logical change per commit, with its tests. Keep moves and formatting in their own commit.
- A pull request needs green CI and an owner's approval. Its description lists what was run and what was not.

## 5. Documentation

- Each fact lives in one place; other documents link to it.
- Update the documents in the same change as the behaviour. A command in a document must work when pasted.
- Record a decision that is costly to reverse as an ADR in `docs/architecture/adr/`.
- Claim only what the code does today. Plans belong in the roadmap.

## 6. Definition of done

1. The behaviour works through its real entry point, not only in a unit test.
2. Tests cover success, failure and the boundary, and the whole suite passes.
3. Black, Ruff and mypy are clean.
4. Documents, roadmap and [changelog](../plan/changelog.md) match the change.
5. Anything not run is reported as NOT RUN, with the reason.
