"""Agents with fixed results, for testing the graph without a model."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.config import Settings
from src.orchestration.controller import OrchestrationController
from src.orchestration.nodes import DEVIATION_NODE, PIPELINE
from src.orchestration.state import WorkflowState, update_budget

TOKENS_PER_CALL = 10

# A result that satisfies every gate in the pipeline.
PASSING: dict[str, Any] = {
    "status": "APPROVED",
    "security_status": "APPROVED",
    "acceptance_status": "APPROVED",
    "files_created": ["src/app.py"],
}


def make_settings(**overrides: Any) -> Settings:
    """Build settings from the environment that conftest sets, with changes."""
    return Settings(**overrides)


class ScriptedAgent:
    """Return the given results in order, repeating the last one.

    A result that is an exception is raised.
    """

    def __init__(self, node: str, results: list[dict[str, Any] | Exception]) -> None:
        self.node = node
        self.results = results
        self.calls = 0

    async def execute(self, state: WorkflowState, **_kwargs: object) -> WorkflowState:
        result = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        if isinstance(result, Exception):
            raise result
        updated = update_budget(state, TOKENS_PER_CALL, 0.01)
        updated["partial_artifacts"] = result
        updated["current_agent"] = self.node
        return updated


def route_to(target: str) -> dict[str, Any]:
    """Build a deviation handler result that sends the work to ``target``."""
    return {"routing_decision": {"target_agent": target, "root_cause": "test"}}


def make_controller(
    settings: Settings,
    overrides: Mapping[str, list[dict[str, Any] | Exception]] | None = None,
    max_iterations: int = 50,
) -> tuple[OrchestrationController, dict[str, ScriptedAgent]]:
    """Build a real controller on scripted agents that pass unless overridden."""
    results: dict[str, list[dict[str, Any] | Exception]] = {
        **{stage.node: [PASSING] for stage in PIPELINE},
        DEVIATION_NODE: [route_to("tier_3_engineer")],
        **(overrides or {}),
    }
    agents = {node: ScriptedAgent(node, r) for node, r in results.items()}
    return (
        OrchestrationController(settings, agents, max_iterations=max_iterations),
        agents,
    )


async def run_to_pause(
    controller: OrchestrationController, workflow_id: str = "wf", request: str = "Go"
) -> WorkflowState:
    """Run until the workflow pauses or ends, and return its last state."""
    states = [state async for state in controller.stream(request, workflow_id)]
    return states[-1]
