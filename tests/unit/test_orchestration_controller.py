"""The compiled graph routes each stage's result to the right next stage."""

from __future__ import annotations

import pytest

from src.config import Settings
from src.exceptions import AgentRejectionError, HumanApprovalTimeoutError
from src.orchestration.controller import OrchestrationController
from src.orchestration.nodes import DEVIATION_NODE, PIPELINE
from src.orchestration.state import create_initial_state
from tests.mocks.scripted_agents import (
    PASSING,
    TOKENS_PER_CALL,
    make_controller,
    make_settings,
    route_to,
)


@pytest.fixture
def settings() -> Settings:
    """Settings without approval gates."""
    return make_settings(human_approval_tier_4=False, human_approval_final=False)


async def test_stages_run_once_in_order_and_complete(settings: Settings) -> None:
    controller, _ = make_controller(settings)

    states = [s async for s in controller.stream("Build it", "wf")]

    assert [s["current_task"] for s in states] == [s.node for s in PIPELINE]
    assert states[-1]["current_phase"] == "completed"
    assert states[-1]["quality_gates_passed"] == [s.node for s in PIPELINE]
    assert states[-1]["budget_used_tokens"] == TOKENS_PER_CALL * len(PIPELINE)


@pytest.mark.parametrize(
    ("node", "bad_result"),
    [
        ("tier_2_dependencies", {"has_license_issues": True}),
        ("tier_3_engineer", {"files_created": []}),
        ("tier_3_static_analysis", {"status": "REJECTED"}),
        ("tier_3_static_analysis", {}),  # No verdict must not pass
        ("tier_3_quality", {"status": "REJECTED"}),
        ("tier_4_security", {"security_status": "REJECTED"}),
        ("tier_4_product", {"acceptance_status": "PENDING"}),
    ],
)
async def test_rejected_stage_is_fixed_and_repeated(
    settings: Settings, node: str, bad_result: dict[str, object]
) -> None:
    target = "tier_2_planner"
    controller, agents = make_controller(
        settings, {node: [bad_result, PASSING], DEVIATION_NODE: [route_to(target)]}
    )

    final = await controller.execute_workflow("Build it", "wf")

    assert final["current_phase"] == "completed"
    assert final["rejection_count"] == 1
    assert agents[DEVIATION_NODE].calls == 1
    assert agents[target].calls == 2
    assert agents[node].calls == 2
    assert agents["tier_1_architect"].calls == 1


async def test_reroute_clears_only_the_gates_that_must_pass_again(
    settings: Settings,
) -> None:
    controller, _ = make_controller(
        settings, {"tier_3_quality": [{"status": "REJECTED"}, PASSING]}
    )

    states = [s async for s in controller.stream("Build it", "wf")]

    rerouted = next(s for s in states if s["routing_decision"])
    assert rerouted["quality_gates_passed"] == [s.node for s in PIPELINE[:7]]


async def test_rejection_raised_by_an_agent_is_charged_and_routed(
    settings: Settings,
) -> None:
    rejection = AgentRejectionError(
        "Requirements", "Validator", "unclear", {"blocking_issues": ["FR-001 vague"]}
    )
    rejection.charged_state = {
        **create_initial_state("wf", "Build it", "wf"),
        "budget_used_tokens": 77,
    }
    controller, _ = make_controller(
        settings,
        {
            "tier_1_validator": [rejection, PASSING],
            DEVIATION_NODE: [route_to("tier_1_requirements")],
        },
    )

    states = [s async for s in controller.stream("Build it", "wf")]

    assert states[1]["blocking_issues"] == ["FR-001 vague"]
    assert states[1]["budget_used_tokens"] == 77
    assert states[-1]["current_phase"] == "completed"


async def test_escalation_stops_the_workflow_as_failed(settings: Settings) -> None:
    controller, agents = make_controller(
        settings,
        {
            "tier_4_security": [{"security_status": "REJECTED"}],
            DEVIATION_NODE: [HumanApprovalTimeoutError("deviation", 1)],
        },
    )

    final = await controller.execute_workflow("Build it", "wf")

    assert final["current_phase"] == "failed"
    assert final["escalation_flag"]
    assert "Security validation" in (final["approval_reason"] or "")
    assert agents["tier_4_product"].calls == 0


async def test_agent_crash_fails_the_run(settings: Settings) -> None:
    controller, _ = make_controller(settings, {"tier_2_planner": [OSError("disk")]})

    with pytest.raises(OSError, match="disk"):
        await controller.execute_workflow("Build it", "wf")


def test_missing_agent_is_named(settings: Settings) -> None:
    with pytest.raises(ValueError, match="tier_5_deployment"):
        OrchestrationController(settings, {})
