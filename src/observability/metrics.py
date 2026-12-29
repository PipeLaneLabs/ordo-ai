"""The Prometheus metrics that the application records, served at ``/metrics``."""

from prometheus_client import Counter, Histogram

workflows_started_total = Counter("workflows_started_total", "Workflows started")

workflows_completed_total = Counter(
    "workflows_completed_total", "Finished workflows, by their status", ["status"]
)

agent_execution_duration = Histogram(
    "agent_execution_duration_seconds",
    "Time per agent, by tier and by whether its gate passed",
    ["agent_name", "tier", "status"],
    buckets=[1, 5, 10, 30, 60, 300, 600],
)

agent_rejections_total = Counter(
    "agent_rejections_total",
    "Rejections per agent",
    ["agent_name", "rejected_by", "reason"],
)

llm_tokens_consumed_total = Counter(
    "llm_tokens_consumed_total",
    "Tokens per agent; token_type is input or output",
    ["provider", "model", "agent_name", "token_type"],
)

llm_cost_usd_total = Counter(
    "llm_cost_usd_total",
    "Cost per agent in USD, as the client calculates it",
    ["provider", "model", "agent_name"],
)

llm_fallback_triggered_total = Counter(
    "llm_fallback_triggered_total",
    "Switches from the primary provider to the fallback",
    ["primary_provider", "fallback_provider"],
)
