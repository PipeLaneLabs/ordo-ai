# Architecture

How the system is built today. Reasons are in the [decision records](adr/), and gaps are in the [roadmap](../plan/roadmap.md).

## Parts

```mermaid
flowchart TB
    WEB[Web app<br/>web/, served at /app/] --> API
    API[REST API<br/>src/main.py, port 8000] --> S1[WorkflowService]
    UI[Chat UI<br/>src/chainlit_app, port 8080] --> S2[WorkflowService]
    S1 & S2 --> C[OrchestrationController<br/>LangGraph graph]
    C --> A[Agents, tiers 0 to 5]
    A --> L[LLM clients<br/>Google Gemini, OpenAI, OpenRouter]
    A --> W[Workspace<br/>one directory per workflow]
    W --> T[Black, Ruff, mypy, pytest]
```

The API and the chat UI are separate processes. Each has its own `WorkflowService`, so neither sees the other's workflows.

| Part | Responsibility |
|---|---|
| `web/` | The web app: live pipeline, files, changes and reviews |
| `src/api/workflow_service.py` | Starts workflows, keeps their status and takes approvals |
| `src/orchestration/controller.py` | Builds the graph, pauses at approval gates and enforces the stage limit |
| `src/orchestration/nodes.py` | `PIPELINE`: the stages, their order and their gates |
| `src/orchestration/budget_guard.py` | Checks the token budget before each model call |
| `src/agents/` | One class per agent, all on `BaseAgent` |
| `src/llm/` | Provider clients, retries and fallback |
| `src/storage/workspace.py` | Resolves generated paths and runs tools |

## A workflow

1. A request creates a workspace directory and an initial `WorkflowState`.
2. Each stage in `PIPELINE` runs its agent, then its gate. An empty list of reasons passes; anything else rejects.
3. A rejection goes to the tier 0 deviation handler, which picks the stage that must fix it. Every stage from there on must pass again.
4. Repeated rejections stop the workflow and leave the issues for a person.
5. A person can approve, or send the work back with comments. The stages from there on run again, and later checks know about the comments too.
6. The graph pauses at the approval gates that are switched on in the settings. By default these are after tier 4 and before the final stage.

| Tier | Stages | Gate |
|---|---|---|
| 1 Planning | requirements, validator, architect | The validator rejects weak requirements |
| 2 Preparation | planner, dependencies, infrastructure, observability | No GPL dependencies |
| 3 Development | engineer, static analysis, quality | Files exist; tools, tests and coverage pass |
| 4 Validation | security, product | Both must say `APPROVED` |
| 5 Delivery | docs, deployment | A person approves first |

## State

The API saves its runs in one SQLite file ([ADR-0006](adr/0006-saved-runs-in-sqlite.md)). After a restart, a run that waited for approval still waits, and one that was at work can be continued. The API must run with one worker. The chat UI keeps its runs in memory. Code for PostgreSQL, Redis and MinIO is in `src/storage/`, but workflows do not depend on it yet.

## Trust boundaries

- **Requests** need a JWT with the right permission. The chat UI has one user with a password, accepts pages only from its own address, and does not start without both. It has no roles or login limits, so keep it on the local machine. The web app has the same user: `POST /auth/login` gives it a token for 12 hours, and five wrong passwords lock an address for a minute. Its page may load nothing from another site, because it shows text that a model wrote.
- **Model output** is untrusted. It reaches the disk and the tools only through `Workspace`, which refuses paths outside the workflow's directory and hides the service's secrets.
- **Generated code** runs in a sandbox without a network and with access to its own project only ([ADR-0005](adr/0005-sandbox-for-generated-code.md)). It can still fill the disk (D-01).
