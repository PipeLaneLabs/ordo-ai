# Changelog

## Unreleased

### Fixed

- The LangGraph graph compiles and runs the real agents. Before, it failed on a reserved state field and every node was a stub.
- All `/workflow` routes work. Before, each one returned 500.
- Refresh tokens are no longer accepted as access tokens.
- The Google API key is sent in a header, so it no longer appears in logged URLs.
- `BudgetGuard.reserve_budget_async` works. Before, it always raised an error.
- The cost of rejected work counts towards the budget.
- The chat UI reads the user's answer in the form that Chainlit returns.
- Validation gates reject a missing or unclear verdict.
- A code block without a file name no longer creates a file called `python`.

### Added

- `python -m src.demo` runs a whole workflow offline.
- Approval gates that pause and resume a workflow, in the API and the chat UI.
- Fallback to the second model provider when the first fails.
- One isolated workspace per workflow.
- Project standards, decision records, `AGENTS.md` and an MIT licence.

### Changed

- The chat UI shows real progress and cost in place of a simulation.
- `POST /workflow/start` returns 202, because the work continues in the background.
- Container ports listen on loopback only, and the API runs one worker.
- Tests run in a temporary directory and no longer write to the repository.
