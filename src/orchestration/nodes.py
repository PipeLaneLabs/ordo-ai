"""Workflow graph nodes: which agent runs where, and what its result must satisfy.

``PIPELINE`` is the single description of the workflow's order. To add a stage, add
an entry; the graph, the routing and the progress figures all follow from it.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

import structlog

from src.exceptions import AgentRejectionError, HumanApprovalTimeoutError
from src.observability.metrics import agent_execution_duration, agent_rejections_total
from src.orchestration.state import WorkflowState, increment_rejection_count

logger = structlog.get_logger()

DEVIATION_NODE = "tier_0_deviation"

Phase = Literal["planning", "preparation", "development", "validation", "delivery"]
Gate = Callable[[dict[str, Any]], list[str]]


class Node(Protocol):
    """A graph node; LangGraph matches the ``state`` parameter by name."""

    async def __call__(self, state: WorkflowState) -> WorkflowState:
        """Run the node and return the new state."""


class Agent(Protocol):
    """What the graph needs from an agent."""

    async def execute(self, state: WorkflowState, **kwargs: object) -> WorkflowState:
        """Run the agent and return the updated state."""


def _status_gate(key: str, label: str, detail_key: str = "") -> Gate:
    """Build a gate that passes only when ``result[key]`` is exactly APPROVED."""

    def gate(result: dict[str, Any]) -> list[str]:
        if result.get(key) == "APPROVED":
            return []
        details = [str(item) for item in result.get(detail_key) or []]
        return details or [f"{label} did not approve (status: {result.get(key)})"]

    return gate


def _license_gate(result: dict[str, Any]) -> list[str]:
    if result.get("has_license_issues"):
        return ["Dependencies include a GPL licence, which the project forbids"]
    return []


def _files_gate(result: dict[str, Any]) -> list[str]:
    errors = [str(error) for error in result.get("errors") or []]
    if errors or not result.get("files_created"):
        return errors or ["The engineer produced no code files"]
    return []


def _examples_gate(result: dict[str, Any]) -> list[str]:
    return [str(problem) for problem in result.get("example_problems") or []]


@dataclass(frozen=True)
class Stage:
    """One step of the workflow.

    Attributes:
        node: Graph node name, prefixed with its tier.
        phase: Workflow phase shown while the stage runs.
        gate: Returns the reasons the agent's result is blocked; empty means pass.
    """

    node: str
    phase: Phase
    gate: Gate | None = None

    @property
    def tier(self) -> int:
        """Tier number taken from the node name."""
        return int(self.node.split("_")[1])


PIPELINE: tuple[Stage, ...] = (
    Stage("tier_1_requirements", "planning"),
    Stage("tier_1_validator", "planning"),  # Raises AgentRejectionError itself
    Stage("tier_1_architect", "planning"),
    Stage("tier_2_planner", "preparation"),
    Stage("tier_2_dependencies", "preparation", _license_gate),
    Stage("tier_2_infrastructure", "preparation"),
    Stage("tier_2_observability", "preparation"),
    Stage("tier_3_engineer", "development", _files_gate),
    Stage(
        "tier_3_static_analysis",
        "development",
        _status_gate("status", "Static analysis", "critical_issues"),
    ),
    Stage(
        "tier_3_quality",
        "development",
        _status_gate("status", "Tests and coverage", "problems"),
    ),
    Stage(
        "tier_4_security",
        "validation",
        _status_gate("security_status", "Security validation", "security_findings"),
    ),
    Stage(
        "tier_4_product",
        "validation",
        _status_gate("acceptance_status", "Product validation", "acceptance_problems"),
    ),
    Stage("tier_5_docs", "delivery", _examples_gate),
    Stage("tier_5_deployment", "delivery"),
)


def make_stage_node(stage: Stage, agent: Agent) -> Node:
    """Wrap an agent as a graph node that applies the stage's gate.

    A rejection is recorded in ``blocking_issues`` for the router. Any other error
    propagates and fails the workflow.
    """

    async def node(state: WorkflowState) -> WorkflowState:
        started = time.monotonic()
        running = state.copy()
        running["current_phase"] = stage.phase
        running["current_task"] = stage.node
        try:
            updated = await agent.execute(running)
            issues = stage.gate(updated["partial_artifacts"]) if stage.gate else []
        except AgentRejectionError as e:
            updated = e.charged_state or running
            issues = [str(i) for i in e.details.get("blocking_issues") or [e.reason]]

        agent_execution_duration.labels(
            agent_name=stage.node,
            tier=str(stage.tier),
            status="rejected" if issues else "passed",
        ).observe(time.monotonic() - started)
        log = logger.bind(workflow_id=state["workflow_id"], node=stage.node)

        updated["blocking_issues"] = issues
        if issues:
            agent_rejections_total.labels(
                agent_name=state["current_agent"],
                rejected_by=stage.node,
                reason="quality_gate",
            ).inc()
            log.warning("stage_rejected", issues=issues)
            rejections = state.get("stage_rejections") or {}
            updated["stage_rejections"] = {
                **rejections,
                stage.node: rejections.get(stage.node, 0) + 1,
            }
            return increment_rejection_count(updated)

        updated["quality_gates_passed"] = [
            *(n for n in state["quality_gates_passed"] if n != stage.node),
            stage.node,
        ]
        if stage is PIPELINE[-1]:
            updated["current_phase"] = "completed"
            updated["completed_at"] = datetime.now(UTC).isoformat()
        log.info("stage_passed", tokens_used=updated["budget_used_tokens"])
        return updated

    return node


def make_deviation_node(agent: Agent) -> Node:
    """Wrap the deviation handler, which picks the stage that must fix a rejection."""

    async def node(state: WorkflowState) -> WorkflowState:
        reason = "; ".join(state["blocking_issues"])
        try:
            updated = await agent.execute(
                state, rejection_reason=reason, rejecting_agent=state["current_task"]
            )
        except HumanApprovalTimeoutError as e:
            # The handler gave up: stop here and leave the issues for a person.
            logger.warning(
                "workflow_escalated", workflow_id=state["workflow_id"], reason=reason
            )
            escalated = (e.charged_state or state).copy()
            escalated["escalation_flag"] = True
            escalated["escalation_details"] = e.details
            escalated["approval_reason"] = reason
            escalated["current_phase"] = "failed"
            return escalated

        decision: Any = updated["partial_artifacts"]["routing_decision"]
        nodes = [stage.node for stage in PIPELINE]
        rejected_by = state["current_task"]
        if rejected_by in nodes and nodes.index(decision["target_agent"]) > nodes.index(
            rejected_by
        ):
            # Going forward would skip the gate that rejected, so repeat that stage.
            decision = {**decision, "target_agent": rejected_by}
        updated["routing_decision"] = {k: str(v) for k, v in decision.items()}
        # Everything from the target onward must pass again.
        redo = nodes[nodes.index(decision["target_agent"]) :]
        updated["quality_gates_passed"] = [
            n for n in state["quality_gates_passed"] if n not in redo
        ]
        return updated

    return node
