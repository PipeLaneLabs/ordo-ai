"""Run a workflow through its LangGraph graph, pausing for human approval."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src.config import Settings
from src.exceptions import BudgetExhaustedError, InfiniteLoopDetectedError
from src.observability.trace import Trace
from src.orchestration.nodes import (
    DEVIATION_NODE,
    PIPELINE,
    Agent,
    make_deviation_node,
    make_stage_node,
)
from src.orchestration.state import WorkflowState, create_initial_state

logger = structlog.get_logger()


class OrchestrationController:
    """Execute workflows through the stages of ``PIPELINE``.

    Each stage passes to the next, or is rejected and goes to the deviation handler,
    which routes it back to the stage that must fix it. The run pauses before the
    stages named by the ``human_approval_*`` settings until ``resume`` is called.

    Attributes:
        graph: The compiled LangGraph graph.
        max_iterations: Stages one ``stream`` or ``resume`` call may run.
        trace: Every model call and tool run of the agents.
    """

    def __init__(
        self,
        settings: Settings,
        agents: Mapping[str, Agent],
        checkpointer: BaseCheckpointSaver[Any] | None = None,
        max_iterations: int = 50,
        trace: Trace | None = None,
    ) -> None:
        """Build the graph.

        Args:
            settings: Budget limits and approval gates.
            agents: One agent for each node: every stage and the deviation node.
            checkpointer: Stores paused workflows (default: in memory; ``restore``
                brings one back after a restart).
            max_iterations: Stage limit that stops a workflow going in circles.
            trace: Where the agents record their model calls and tool runs.

        Raises:
            ValueError: If a node has no agent.
        """
        nodes = [DEVIATION_NODE, *(stage.node for stage in PIPELINE)]
        missing = [node for node in nodes if node not in agents]
        if missing:
            raise ValueError(f"No agent for: {', '.join(missing)}")
        self.settings = settings
        self.max_iterations = max_iterations
        self.trace = trace or Trace()
        self.graph = self._build_graph(agents, checkpointer or InMemorySaver())

    async def stream(
        self, user_request: str, workflow_id: str
    ) -> AsyncIterator[WorkflowState]:
        """Start a workflow and yield the state after each stage.

        The last state tells the outcome: ``current_phase`` is ``completed``,
        ``paused`` (waiting for approval) or ``failed`` (escalated to a person).

        Raises:
            BudgetExhaustedError: If the workflow uses up its budget.
            InfiniteLoopDetectedError: If ``max_iterations`` is reached.
        """
        state = create_initial_state(workflow_id, user_request, trace_id=workflow_id)
        state["budget_remaining_tokens"] = self.settings.max_tokens_per_workflow
        state["budget_remaining_usd"] = self.settings.max_monthly_budget_usd
        async for update in self._run(state, workflow_id):
            yield update

    async def restore(self, state: WorkflowState, node: str) -> None:
        """Put back a workflow from before a restart, as it was after ``node`` ended.

        ``resume`` and ``send_back`` then work as if it had just paused there.
        """
        await self.graph.aupdate_state(
            self._config(state["workflow_id"]), dict(state), as_node=node
        )

    def needs_approval(self, node: str) -> bool:
        """Return whether a person must approve before this node runs."""
        return node in self._approval_points()

    async def resume(self, workflow_id: str) -> AsyncIterator[WorkflowState]:
        """Continue a paused workflow after approval; yields and raises as ``stream``.

        Raises:
            ValueError: If the workflow is not paused.
        """
        snapshot = await self.graph.aget_state(self._config(workflow_id))
        if not snapshot.next:
            raise ValueError(f"Workflow {workflow_id} is not waiting for approval")
        async for update in self._run(None, workflow_id):
            yield update

    async def send_back(
        self, workflow_id: str, target: str, comments: str
    ) -> AsyncIterator[WorkflowState]:
        """Return a paused workflow to an earlier stage, with a person's comments.

        Everything from that stage on runs again, and the same gates apply.

        Raises:
            ValueError: If the workflow is not paused, or ``target`` is not a stage
                that has already run.
        """
        config = self._config(workflow_id)
        snapshot = await self.graph.aget_state(config)
        nodes = [stage.node for stage in PIPELINE]
        if not snapshot.next:
            raise ValueError(f"Workflow {workflow_id} is not waiting for approval")
        if target not in nodes[: nodes.index(snapshot.next[0])]:
            raise ValueError(f"{target} has not run yet")
        state = snapshot.values
        redo = nodes[nodes.index(target) :]
        await self.graph.aupdate_state(
            config,
            {
                "blocking_issues": [f"A person asked for a change: {comments}"],
                "routing_decision": {"target_agent": target},
                # Later stages judge the work by the request, so it must say this too.
                "user_request": f"{state['user_request']}\n\n"
                f"Changes that the user asked for after a review:\n{comments}",
                "quality_gates_passed": [
                    node for node in state["quality_gates_passed"] if node not in redo
                ],
            },
            as_node=DEVIATION_NODE,
        )
        async for update in self._run(None, workflow_id):
            yield update

    async def execute_workflow(
        self, user_request: str, workflow_id: str
    ) -> WorkflowState:
        """Run ``stream`` to its end and return the last state."""
        state = create_initial_state(workflow_id, user_request, trace_id=workflow_id)
        async for update in self.stream(user_request, workflow_id):
            state = update
        return state

    async def _run(
        self, graph_input: WorkflowState | None, workflow_id: str
    ) -> AsyncIterator[WorkflowState]:
        config = self._config(workflow_id)
        iterations = 0
        async for update in self.graph.astream(
            graph_input, config, stream_mode="updates"
        ):
            for node, state in update.items():
                if node == "__interrupt__":
                    continue
                iterations += 1
                self._check_limits(state, iterations)
                yield state

        snapshot = await self.graph.aget_state(config)
        if snapshot.next:
            paused: WorkflowState = snapshot.values.copy()  # type: ignore[assignment]
            paused["current_phase"] = "paused"
            paused["awaiting_human_approval"] = True
            paused["approval_gate"] = snapshot.next[0]
            logger.info(
                "workflow_paused", workflow_id=workflow_id, before=snapshot.next[0]
            )
            yield paused

    def _check_limits(self, state: WorkflowState, iterations: int) -> None:
        if state["budget_remaining_tokens"] <= 0:
            raise BudgetExhaustedError(
                budget_type="tokens",
                limit=self.settings.max_tokens_per_workflow,
                used=state["budget_used_tokens"],
            )
        finished = state["current_phase"] in ("completed", "failed")
        if iterations >= self.max_iterations and not finished:
            raise InfiniteLoopDetectedError(
                agent_name=state["current_agent"],
                max_iterations=self.max_iterations,
                current_state=state["current_phase"],
            )

    def _config(self, workflow_id: str) -> RunnableConfig:
        return {
            "configurable": {"thread_id": workflow_id},
            # LangGraph's own limit must not trigger before ours.
            "recursion_limit": self.max_iterations + 1,
        }

    def _build_graph(
        self, agents: Mapping[str, Agent], checkpointer: BaseCheckpointSaver[Any]
    ) -> CompiledStateGraph[WorkflowState, None, WorkflowState, WorkflowState]:
        graph = StateGraph(WorkflowState)
        graph.add_node(DEVIATION_NODE, make_deviation_node(agents[DEVIATION_NODE]))
        next_nodes = [*(stage.node for stage in PIPELINE[1:]), END]
        for stage, next_node in zip(PIPELINE, next_nodes, strict=True):
            graph.add_node(stage.node, make_stage_node(stage, agents[stage.node]))
            graph.add_conditional_edges(
                stage.node,
                _stage_router(next_node),
                [next_node, DEVIATION_NODE],
            )
        graph.add_conditional_edges(
            DEVIATION_NODE, route_deviation, [*(s.node for s in PIPELINE), END]
        )
        graph.set_entry_point(PIPELINE[0].node)
        return graph.compile(
            checkpointer=checkpointer,
            interrupt_before=self._approval_points(),
            interrupt_after=(
                [DEVIATION_NODE] if self.settings.human_approval_tier_0 else []
            ),
        )

    def _approval_points(self) -> list[str]:
        """Return the nodes that wait for a person: the first after each gated tier."""
        s = self.settings
        gates = {
            "tier_2_planner": s.human_approval_tier_1,
            "tier_3_engineer": s.human_approval_tier_2,
            "tier_4_security": s.human_approval_tier_3,
            "tier_5_docs": s.human_approval_tier_4,
            "tier_5_deployment": s.human_approval_final,
        }
        return [node for node, enabled in gates.items() if enabled]


def _stage_router(next_node: str) -> Any:
    def route(state: WorkflowState) -> str:
        return DEVIATION_NODE if state["blocking_issues"] else next_node

    return route


def route_deviation(state: WorkflowState) -> str:
    """Return the stage chosen by the deviation handler, or END if it escalated."""
    if state["escalation_flag"]:
        return END
    return state["routing_decision"]["target_agent"]
