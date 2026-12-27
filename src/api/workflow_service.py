"""Run workflows in the background and keep their status for the API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from uuid import UUID, uuid4

import structlog

from src.api.run_log import RunLog
from src.api.schemas import (
    AgentTier,
    EventKind,
    FileRevision,
    RunResponse,
    RunSummary,
    WorkflowStatus,
    WorkflowStatusResponse,
)
from src.config import Settings, settings
from src.exceptions import (
    BudgetExhaustedError,
    InfiniteLoopDetectedError,
    LLMProviderError,
    WorkflowError,
)
from src.observability.metrics import workflows_completed_total, workflows_started_total
from src.observability.trace import LogEntry, LogText
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.controller import OrchestrationController
from src.orchestration.factory import build_controller
from src.orchestration.nodes import PIPELINE
from src.orchestration.state import WorkflowState
from src.storage.workspace import Workspace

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
    request: str
    log: RunLog
    demo: bool = False
    models: tuple[str, str] = ("", "")
    failure: str | None = None
    passed: list[str] = field(default_factory=list)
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
        self,
        user_request: str,
        controller_factory: ControllerFactory | None = None,
        *,
        demo: bool = False,
        models: tuple[str, str] = ("", ""),
    ) -> WorkflowStatusResponse:
        """Begin a workflow in the background and return its first status.

        Args:
            user_request: What the agents should build.
            controller_factory: Builds this workflow only, for example with the
                user's own key and models.
            demo: The replies are scripted, so the run costs nothing.
            models: The model for most agents, and for those that write code. Only
                shown to people: the factory decides what runs.
        """
        workflow_id = uuid4()
        controller = (controller_factory or self._build)(str(workflow_id))
        now = datetime.now(UTC)
        record = _Record(
            controller=controller,
            request=user_request,
            log=RunLog(
                Workspace(Path(self._settings.workspace_dir) / str(workflow_id)), now
            ),
            demo=demo,
            models=models,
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
        record = self._waiting(workflow_id)
        if approve:
            gate = record.log.events[-1].stage
            record.log.add(EventKind.APPROVED, gate)
            record.log.running = gate
            self._set(record, status=WorkflowStatus.IN_PROGRESS)
            self._follow(record, record.controller.resume(str(workflow_id)))
        else:
            record.log.add(EventKind.STOPPED, record.log.events[-1].stage)
            self._finish(record, WorkflowStatus.REJECTED)
        return record.status

    def send_back(
        self, workflow_id: UUID, target: str, comments: str
    ) -> WorkflowStatusResponse:
        """Return a waiting workflow to an earlier stage, with a person's comments.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
            NotAwaitingApprovalError: If it is not waiting, or the stage has not run.
        """
        record = self._waiting(workflow_id)
        gate = record.log.events[-1].stage
        nodes = [stage.node for stage in PIPELINE]
        if nodes.index(target) >= nodes.index(gate):
            raise NotAwaitingApprovalError("That stage has not run yet")
        record.log.add(EventKind.SENT_BACK, gate, [comments], target=target)
        record.log.running = target
        self._set(record, status=WorkflowStatus.IN_PROGRESS)
        self._follow(
            record, record.controller.send_back(str(workflow_id), target, comments)
        )
        return record.status

    def stop(self, workflow_id: UUID) -> WorkflowStatusResponse:
        """Stop a workflow that is running or waiting. A finished one stays as it is.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
        """
        record = self._record(workflow_id)
        if record.status.completed_at is None:
            if record.task and not record.task.done():
                record.task.cancel()
            stage = record.log.running or record.status.current_agent
            record.log.running = None
            record.log.add(EventKind.STOPPED, stage)
            self._finish(record, WorkflowStatus.CANCELLED)
        return record.status

    def list_runs(self) -> list[RunSummary]:
        """Return every run that this process knows, the newest first."""
        return [
            RunSummary(
                **record.status.model_dump(),
                user_request=record.request,
                demo=record.demo,
                passed_stages=record.passed,
                rejections=sum(
                    event.kind is EventKind.REJECTED for event in record.log.events
                ),
            )
            for record in reversed(self._records.values())
        ]

    def run(self, workflow_id: UUID) -> RunResponse:
        """Return a run with everything that happened in it.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
        """
        record = self._record(workflow_id)
        return RunResponse(
            **record.status.model_dump(),
            user_request=record.request,
            demo=record.demo,
            model=record.models[0],
            code_model=record.models[1],
            running_stage=record.log.running,
            failure=record.failure,
            events=record.log.events,
        )

    def files(self, workflow_id: UUID) -> dict[str, list[FileRevision]]:
        """Return every version of every file that the run wrote.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
        """
        return self._record(workflow_id).log.files

    def logs(self, workflow_id: UUID) -> list[LogEntry]:
        """Return every model call and tool run, also the ones that still run.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
        """
        return self._record(workflow_id).controller.trace.entries

    def log_text(self, workflow_id: UUID, number: int) -> LogText:
        """Return what one model call or tool run was given, and what came back.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
            LookupError: If the run has no such log entry.
        """
        return self._record(workflow_id).controller.trace.text(number)

    def _waiting(self, workflow_id: UUID) -> _Record:
        record = self._record(workflow_id)
        if record.status.status is not WorkflowStatus.APPROVAL_NEEDED:
            raise NotAwaitingApprovalError(
                f"Workflow is {record.status.status.value}, not waiting for approval"
            )
        return record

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
            if record.status.completed_at is None:
                self._finish(record, WorkflowStatus.CANCELLED)
            raise
        except Exception as e:
            # Task boundary: record the failure, or it would be lost with the task.
            logger.exception("workflow_failed", workflow_id=workflow_id)
            record.failure = _explain(e)
            stage = record.log.running or record.status.current_agent
            record.log.running = None
            record.log.add(EventKind.FAILED, stage, [record.failure])
            self._finish(record, WorkflowStatus.FAILED)

    def _apply(self, record: _Record, state: WorkflowState) -> None:
        """Copy the graph's state into the API status."""
        record.log.add_stage(state)
        record.passed = list(state["quality_gates_passed"])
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


def _explain(error: Exception) -> str:
    """Say why a run failed, without details that only belong in the server's log."""
    if isinstance(error, BudgetExhaustedError):
        return "The run used up its budget."
    if isinstance(error, InfiniteLoopDetectedError):
        return "The agents kept sending the work around in circles."
    if isinstance(error, LLMProviderError):
        code = error.details.get("status_code")
        reasons = {401: "the key was refused", 403: "the key was refused"}
        reasons[429] = "the limit or the credit of the key is used up"
        reason = reasons.get(code) if isinstance(code, int) else None
        return f"The model provider did not answer: {reason or 'see the server log'}."
    return "Something went wrong in the app. The server log has the reason."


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
