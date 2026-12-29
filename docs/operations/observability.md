# Observability

What the system records today. Planned work is in the [roadmap](../plan/roadmap.md).

## Logs

structlog writes to standard output: JSON when `ENVIRONMENT=production`, readable text otherwise. `LOG_LEVEL` sets the level. Every entry has `service`, `environment` and `version`.

| Event | Meaning |
|---|---|
| `stage_passed` | A stage and its gate passed, with the tokens used so far |
| `stage_rejected` | A gate rejected a stage, with the reasons |
| `workflow_escalated` | The deviation handler gave up, and a person must look |

## Metrics

Prometheus reads `/metrics` on the API. These metrics are recorded:

| Metric | Labels or meaning |
|---|---|
| `workflows_started_total` | Workflows started |
| `workflows_completed_total` | Finished workflows, by `status` |
| `agent_execution_duration_seconds` | Time per agent |
| `agent_rejections_total` | Rejections per agent |
| `llm_tokens_consumed_total` | Tokens per agent and `token_type` |
| `llm_cost_usd_total` | Cost per agent, as the client calculates it |
| `llm_fallback_triggered_total` | Switches to the second provider |

## Health

- `/health` says that the process is running.
- `/ready` tries the file of saved runs and the sandbox. It answers 503 if a new workflow could not run.

## Not available

There is no distributed tracing, no alert rules and no ready-made Grafana dashboard. Grafana starts with Prometheus as a data source only.
