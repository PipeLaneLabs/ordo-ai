# ADR-0006: Runs are saved in one SQLite file

**Status:** accepted by the owner, 2026-12-27; replaces [ADR-0002](0002-in-memory-workflow-state.md)

## Context

A restart lost every run: work that waits for an approval, finished results, and the log that shows what the agents did and what it cost. The plan named PostgreSQL. That is a second server, which a codespace does not start, and the app has one worker and one user.

## Decision

- The API saves its runs in one SQLite file, `RUNS_DATABASE`, with Python's own `sqlite3`. `RunStore` keeps one JSON document for each run, and beside it the file versions and the long log texts, which are written once.
- A run is saved after every stage, every decision and every model call or tool run.
- LangGraph keeps its state in memory. After a restart, `OrchestrationController.restore` puts the last saved state back, and the graph works out what comes next. So the app does not depend on LangGraph's own storage format.
- A run that waits for approval still waits. **A run that was at work is marked `interrupted`, and goes on only when a person says so.** It costs money, and it may be what stopped the server.
- Only one process can open the file. A second server does not start.

## Consequences

- The stage that was at work starts again, so its model calls are paid twice. The log and the monthly limit count every call that ended. A call that was under way when the server died is not counted, because its cost is not known. The run's own total counts only finished stages.
- The monthly limit now includes what was spent before a restart.
- Prompts, answers and generated code are on the disk without encryption. Only the service's user may read the file. The app's own secrets are removed from the log before it is saved.
- The chat UI is another process and still keeps its runs in memory. This also means that a playground user's key is never saved.
- Several workers or servers need PostgreSQL. `RunStore` is the only class that would change, but runs would also need an owner among the servers.
- Nothing deletes old runs yet (D-13).
