"""WorkflowService runs controllers in the background and reports their real state."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import pytest

from src.api.schemas import WorkflowStatus
from src.api.workflow_service import (
    NotAwaitingApprovalError,
    WorkflowNotFoundError,
    WorkflowService,
)
from src.orchestration.nodes import PIPELINE
from tests.mocks.scripted_agents import TOKENS_PER_CALL, make_controller, make_settings


REQUEST = "Build a small service"


def make_service(
    overrides: dict[str, list[dict[str, Any] | Exception]] | None = None,
    **settings: Any,
) -> WorkflowService:
    app_settings = make_settings(**{"human_approval_tier_4": False, **settings})
    return WorkflowService(
        app_settings, lambda _id: make_controller(app_settings, overrides)[0]
    )


async def settle(service: WorkflowService) -> None:
    """Wait for the background work to reach a pause or an end."""
    for record in service._records.values():
        assert record.task is not None
        await record.task


async def test_approved_workflow_completes_with_real_figures() -> None:
    service = make_service()
    started = service.start(REQUEST)
    assert started.status is WorkflowStatus.PENDING

    await settle(service)
    paused = service.get(started.workflow_id)
    assert paused.status is WorkflowStatus.APPROVAL_NEEDED
    assert paused.budget_used_tokens == TOKENS_PER_CALL * (len(PIPELINE) - 1)
    assert 0 < paused.progress < 100

    service.decide(started.workflow_id, approve=True)
    await settle(service)
    done = service.get(started.workflow_id)
    assert (done.status, done.progress) == (WorkflowStatus.COMPLETED, 100)
    assert done.completed_at is not None


async def test_rejected_workflow_stops_and_takes_no_second_decision() -> None:
    service = make_service()
    workflow_id = service.start(REQUEST).workflow_id
    await settle(service)

    assert service.decide(workflow_id, approve=False).status is WorkflowStatus.REJECTED
    with pytest.raises(NotAwaitingApprovalError):
        service.decide(workflow_id, approve=True)


async def test_second_approval_does_not_resume_twice() -> None:
    service = make_service()
    workflow_id = service.start(REQUEST).workflow_id
    await settle(service)

    service.decide(workflow_id, approve=True)
    with pytest.raises(NotAwaitingApprovalError):
        service.decide(workflow_id, approve=True)
    await settle(service)


async def test_crash_is_reported_as_failed() -> None:
    service = make_service({"tier_2_planner": [RuntimeError("boom")]})
    workflow_id = service.start(REQUEST).workflow_id

    await settle(service)

    assert service.get(workflow_id).status is WorkflowStatus.FAILED


async def test_shutdown_cancels_running_workflows() -> None:
    service = make_service()
    workflow_id = service.start(REQUEST).workflow_id
    await asyncio.sleep(0)

    await service.shutdown()

    assert service.get(workflow_id).status is WorkflowStatus.CANCELLED


def test_unknown_workflow_is_an_error() -> None:
    with pytest.raises(WorkflowNotFoundError):
        make_service().get(uuid4())
