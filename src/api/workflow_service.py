"""Run workflows in the background and keep their status for the API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from uuid import UUID, uuid4

import structlog

from src.api.schemas import AgentTier, WorkflowStatus, WorkflowStatusResponse
from src.config import Settings, settings
from src.exceptions import WorkflowError
from src.observability.metrics import workflows_completed_total, workflows_started_total
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.controller import OrchestrationController
from src.orchestration.factory import build_controller
from src.orchestration.nodes import PIPELINE
from src.orchestration.state import WorkflowState

logger = structlog.get_logger()

ControllerFactory = Callable[[str], OrchestrationController]

_PHASE_STATUS = {
    "completed": WorkflowStatus.COMPLETED,
    "paused": WorkflowStatus.APPROVAL_NEEDED,
    "failed": WorkflowStatus.FAILED,
}


class WorkflowNotFoundError(WorkflowError):
    """Raised when no workflow has the given ID."""


class NotAwaitingApprovalError(WorkflowError):
    """Raised when a decision arrives for a workflow that is not paused."""


@dataclass
class _Record:
    status: WorkflowStatusResponse
    controller: OrchestrationController
    task: asyncio.Task[None] | None = field(default=None)


class WorkflowService:
    """Start, inspect and approve workflows.

    Records and paused workflows live in this process's memory: they are lost on a
    restart and are not shared between server workers.
    """

    def __init__(
        self, app_settings: Settings, controller_factory: ControllerFactory
    ) -> None:
        self._settings = app_settings
        self._build = controller_factory
        self._records: dict[UUID, _Record] = {}

    def start(
        self, user_request: str, controller_factory: ControllerFactory | None = None
    ) -> WorkflowStatusResponse:
        """Begin a workflow in the background and return its first status.

        Args:
            user_request: What the agents should build.
            controller_factory: Builds this workflow only, for example with the
                user's own key and models.
        """
        workflow_id = uuid4()
        controller = (controller_factory or self._build)(str(workflow_id))
        now = datetime.now(UTC)
        record = _Record(
            controller=controller,
            status=WorkflowStatusResponse(
                workflow_id=workflow_id,
                status=WorkflowStatus.PENDING,
                current_phase="planning",
                current_agent="",
                current_tier=AgentTier.TIER_1,
                progress=0.0,
                created_at=now,
                updated_at=now,
                completed_at=None,
                budget_used_tokens=0,
                budget_used_cost=0.0,
                budget_remaining_tokens=self._settings.max_tokens_per_workflow,
                budget_remaining_cost=self._settings.max_monthly_budget_usd,
            ),
        )
        self._records[workflow_id] = record
        workflows_started_total.inc()
        self._follow(record, controller.stream(user_request, str(workflow_id)))
        return record.status

    def get(self, workflow_id: UUID) -> WorkflowStatusResponse:
        """Return the workflow's current status.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
        """
        return self._record(workflow_id).status

    def decide(self, workflow_id: UUID, *, approve: bool) -> WorkflowStatusResponse:
        """Resume or reject a workflow that is waiting for approval.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
            NotAwaitingApprovalError: If the workflow is not waiting. A repeated
                decision ends here, so it cannot resume a workflow twice.
        """
        record = self._record(workflow_id)
        if record.status.status is not WorkflowStatus.APPROVAL_NEEDED:
            raise NotAwaitingApprovalError(
                f"Workflow is {record.status.status.value}, not waiting for approval"
            )
        if approve:
            self._set(record, status=WorkflowStatus.IN_PROGRESS)
            self._follow(record, record.controller.resume(str(workflow_id)))
        else:
            self._finish(record, WorkflowStatus.REJECTED)
        return record.status

    async def shutdown(self) -> None:
        """Cancel running workflows and wait until they have stopped."""
        tasks = [r.task for r in self._records.values() if r.task and not r.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _record(self, workflow_id: UUID) -> _Record:
        try:
            return self._records[workflow_id]
        except KeyError:
            raise WorkflowNotFoundError(f"No workflow {workflow_id}") from None

    def _follow(self, record: _Record, states: AsyncIterator[WorkflowState]) -> None:
        record.task = asyncio.create_task(self._consume(record, states))

    async def _consume(
        self, record: _Record, states: AsyncIterator[WorkflowState]
    ) -> None:
        workflow_id = str(record.status.workflow_id)
        try:
            async for state in states:
                self._apply(record, state)
        except asyncio.CancelledError:
            self._finish(record, WorkflowStatus.CANCELLED)
            raise
        except Exception:
            # Task boundary: record the failure, or it would be lost with the task.
            logger.exception("workflow_failed", workflow_id=workflow_id)
            self._finish(record, WorkflowStatus.FAILED)

    def _apply(self, record: _Record, state: WorkflowState) -> None:
        """Copy the graph's state into the API status."""
        done = len(state["quality_gates_passed"])
        node = state["current_task"]
        self._set(
            record,
            status=_PHASE_STATUS.get(
                state["current_phase"], WorkflowStatus.IN_PROGRESS
            ),
            current_phase=state["current_phase"],
            current_agent=state["current_agent"],
            current_tier=AgentTier(int(node.split("_")[1])),
            progress=round(100 * done / len(PIPELINE), 1),
            budget_used_tokens=state["budget_used_tokens"],
            budget_used_cost=state["budget_used_usd"],
            budget_remaining_tokens=max(0, state["budget_remaining_tokens"]),
            budget_remaining_cost=max(0.0, state["budget_remaining_usd"]),
        )
        if record.status.status in (WorkflowStatus.COMPLETED, WorkflowStatus.FAILED):
            self._finish(record, record.status.status)

    def _finish(self, record: _Record, status: WorkflowStatus) -> None:
        workflows_completed_total.labels(status=status.value).inc()
        self._set(record, status=status, completed_at=datetime.now(UTC))

    @staticmethod
    def _set(record: _Record, **changes: object) -> None:
        record.status = record.status.model_copy(
            update={**changes, "updated_at": datetime.now(UTC)}
        )


@lru_cache(maxsize=1)
def shared_budget_guard() -> BudgetGuard:
    """Return the guard that holds the monthly limit for the owner's keys."""
    return BudgetGuard()


@lru_cache(maxsize=1)
def get_workflow_service() -> WorkflowService:
    """Return the process-wide service; tests override this dependency."""
    return WorkflowService(
        settings,
        lambda workflow_id: build_controller(
            settings, workflow_id, budget_guard=shared_budget_guard()
        ),
    )
