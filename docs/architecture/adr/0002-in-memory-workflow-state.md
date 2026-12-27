# ADR-0002: Workflow state stays in memory for now

**Status:** replaced by [ADR-0006](0006-saved-runs-in-sqlite.md), 2026-12-27

## Context

The PostgreSQL checkpointer is incomplete: it lacks methods that LangGraph calls and hides its errors. The database schema is also defined in three places that disagree. Using it would look durable without being so.

## Decision

`OrchestrationController` uses LangGraph's `InMemorySaver`, and `WorkflowService` keeps its records in a dictionary. The controller accepts any checkpointer, so a durable one can replace it without changing the graph.

## Consequences

- A restart loses running and paused workflows.
- The API must run with one worker.
- The chat UI and the API are separate processes and do not see each other's workflows.
