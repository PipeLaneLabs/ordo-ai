"""Approval gates, budget limit and loop limit of the compiled graph."""

from __future__ import annotations

import pytest

from src.exceptions import BudgetExhaustedError, InfiniteLoopDetectedError
from src.orchestration.nodes import DEVIATION_NODE, PIPELINE
from tests.mocks.scripted_agents import make_controller, make_settings, route_to


NO_GATES = {"human_approval_tier_4": False, "human_approval_final": False}


@pytest.mark.parametrize(
    ("setting", "node"),
    [
        ("human_approval_tier_1", "tier_2_planner"),
        ("human_approval_tier_2", "tier_3_engineer"),
        ("human_approval_tier_3", "tier_4_security"),
        ("human_approval_tier_4", "tier_5_docs"),
        ("human_approval_final", "tier_5_deployment"),
    ],
)
async def test_gate_pauses_before_its_stage_until_resumed(
    setting: str, node: str
) -> None:
    controller, agents = make_controller(make_settings(**{**NO_GATES, setting: True}))

    paused = await controller.execute_workflow("Build it", "wf")

    assert paused["current_phase"] == "paused"
    assert paused["approval_gate"] == node
    assert agents[node].calls == 0

    resumed = [s async for s in controller.resume("wf")]

    assert resumed[-1]["current_phase"] == "completed"
    assert all(agents[stage.node].calls == 1 for stage in PIPELINE)


async def test_finished_workflow_cannot_be_resumed() -> None:
    controller, _ = make_controller(make_settings(**NO_GATES))
    await controller.execute_workflow("Build it", "wf")

    with pytest.raises(ValueError, match="not waiting"):
        await anext(controller.resume("wf"))


async def test_workflows_do_not_share_state() -> None:
    controller, _ = make_controller(make_settings(human_approval_final=True))
    await controller.execute_workflow("First", "one")
    await controller.execute_workflow("Second", "two")

    state = await anext(controller.resume("one"))

    assert (state["workflow_id"], state["user_request"]) == ("one", "First")


async def test_used_up_budget_stops_the_workflow() -> None:
    controller, agents = make_controller(
        make_settings(**NO_GATES, max_tokens_per_workflow=25)
    )

    with pytest.raises(BudgetExhaustedError):
        await controller.execute_workflow("Build it", "wf")

    assert agents["tier_1_architect"].calls == 1  # Third call: 30 of 25 tokens
    assert agents["tier_2_planner"].calls == 0


async def test_endless_rejections_hit_the_iteration_limit() -> None:
    controller, _ = make_controller(
        make_settings(**NO_GATES),
        {
            "tier_3_quality": [{"status": "REJECTED"}],
            DEVIATION_NODE: [route_to("tier_3_quality")],
        },
        max_iterations=20,
    )

    with pytest.raises(InfiniteLoopDetectedError):
        await controller.execute_workflow("Build it", "wf")
