"""Run workflows in the background and keep their status for the API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from uuid import UUID, uuid4

import structlog

from src.api.controllers import ControllerFactory, rebuild, shared_budget_guard
from src.api.github import GitHub
from src.api.product import to_pull_request
from src.api.run_archive import RunArchive, RunRecord, spent_since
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
    ConfigurationError,
    InfiniteLoopDetectedError,
    LLMProviderError,
    WorkflowError,
)
from src.observability.metrics import workflows_completed_total, workflows_started_total
from src.observability.trace import LogEntry, LogState, LogText
from src.orchestration.controller import OrchestrationController
from src.orchestration.factory import build_controller
from src.orchestration.nodes import DEVIATION_NODE, PIPELINE
from src.orchestration.state import WorkflowState
from src.storage.run_store import RunStore
from src.storage.workspace import Workspace

logger = structlog.get_logger()

# How the reason starts when a run ended because of the model provider
PROVIDER_SILENT = "The model provider did not answer"

# Makes the factory for a run from before a restart: demo or not, and its models.
Rebuild = Callable[..., ControllerFactory]
# What began the present stretch of work is behind these two in the log.
_RESTARTS = frozenset({EventKind.INTERRUPTED, EventKind.CONTINUED})

_WORKING = frozenset({WorkflowStatus.PENDING, WorkflowStatus.IN_PROGRESS})
_PHASE_STATUS = {
    "completed": WorkflowStatus.COMPLETED,
    "paused": WorkflowStatus.APPROVAL_NEEDED,
    "failed": WorkflowStatus.FAILED,
}


class WorkflowNotFoundError(WorkflowError):
    """Raised when no workflow has the given ID."""


class NotAwaitingApprovalError(WorkflowError):
    """Raised when a decision arrives for a workflow that does not wait for it."""


class WorkflowService:
    """Start, inspect and approve workflows.

    Runs live in this process's memory, so there can be one server worker. After
    ``open`` they are also saved, and survive a restart.
    """

    def __init__(
        self,
        app_settings: Settings,
        controller_factory: ControllerFactory,
        rebuild: Rebuild | None = None,
    ) -> None:
        """Create a service without any runs.

        Args:
            app_settings: Budget limits and the directory of the workspaces.
            controller_factory: Builds the controller of a new run.
            rebuild: Returns the factory for a run from before a restart (default:
                always ``controller_factory``).
        """
        self._settings = app_settings
        self._build = controller_factory
        self._rebuild = rebuild or (lambda **_: controller_factory)
        self._records: dict[UUID, RunRecord] = {}
        self._archive: RunArchive | None = None
        self._proposing: set[UUID] = set()

    def open(self, store: RunStore) -> None:
        """Bring back the saved runs, and save every run from now on.

        A run that was at work when the server stopped does not go on by itself: it
        costs money, and it may be what stopped the server.
        """
        self._archive = RunArchive(store, Path(self._settings.workspace_dir))
        for record in self._archive.load():
            self._records[record.status.workflow_id] = record
            if record.status.status in _WORKING:
                self._archive.read_texts(record)
                self._interrupt(record, at=record.status.updated_at)

    def storage_problem(self) -> str | None:
        """Say why runs cannot be saved, or None if they can."""
        if not self._archive:
            return "the saved runs are not open"
        return self._archive.problem()

    def spent_this_month(self) -> float:
        """Return what the runs that this server knows cost this month, in USD."""
        now = datetime.now(UTC)
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return spent_since(list(self._records.values()), start)

    def start(
        self,
        user_request: str,
        controller_factory: ControllerFactory | None = None,
        *,
        demo: bool = False,
        models: tuple[str, str] = ("", ""),
        role_models: dict[str, str] | None = None,
    ) -> WorkflowStatusResponse:
        """Begin a workflow in the background and return its first status.

        Args:
            user_request: What the agents should build.
            controller_factory: Builds this workflow only, for example with the
                user's own key and models.
            demo: The replies are scripted, so the run costs nothing.
            models: The model for most agents, and for those that write code. The
                factory decides what runs; these are shown, and used after a restart.
            role_models: The same, for roles with a model of their own.
        """
        workflow_id = uuid4()
        controller = (controller_factory or self._build)(str(workflow_id))
        now = datetime.now(UTC)
        record = RunRecord(
            controller=controller,
            trace=controller.trace,
            request=user_request,
            log=RunLog(
                Workspace(Path(self._settings.workspace_dir) / str(workflow_id)), now
            ),
            demo=demo,
            models=models,
            role_models=role_models or {},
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
        self._watch_steps(record)
        self._save(record)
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
            controller = self._controller(record)
            gate = record.log.events[-1].stage
            record.log.add(EventKind.APPROVED, gate)
            record.log.running = gate
            self._set(record, status=WorkflowStatus.IN_PROGRESS)
            self._follow(record, controller.resume(record.id))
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
        controller = self._controller(record)
        record.log.add(EventKind.SENT_BACK, gate, [comments], target=target)
        record.log.running = target
        self._set(record, status=WorkflowStatus.IN_PROGRESS)
        self._follow(record, controller.send_back(record.id, target, comments))
        return record.status

    def continue_run(self, workflow_id: UUID) -> WorkflowStatusResponse:
        """Go on with a run that the server's stop interrupted.

        The stage that was at work starts again. If a person still had to approve it,
        the run waits for that instead.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
            NotAwaitingApprovalError: If the run was not interrupted.
        """
        record = self._record(workflow_id)
        if record.status.status is not WorkflowStatus.INTERRUPTED:
            raise NotAwaitingApprovalError(
                f"Workflow is {record.status.status.value}, not interrupted"
            )
        controller = self._controller(record)
        stage = record.log.running or PIPELINE[0].node
        before = next(
            (e for e in reversed(record.log.events) if e.kind not in _RESTARTS), None
        )
        last = before.kind if before else None
        record.log.add(EventKind.CONTINUED, stage)
        decided = last in (EventKind.APPROVED, EventKind.SENT_BACK)
        if controller.needs_approval(stage) and not decided:
            record.log.running = None
            record.log.add(EventKind.APPROVAL_NEEDED, stage)
            self._set(record, status=WorkflowStatus.APPROVAL_NEEDED)
            return record.status
        self._set(record, status=WorkflowStatus.IN_PROGRESS)
        if before and last is EventKind.SENT_BACK:
            comments = "\n".join(before.issues)
            states = controller.send_back(record.id, stage, comments)
        elif record.state:
            states = controller.resume(record.id)
        else:
            states = controller.stream(record.request, record.id)
        self._follow(record, states)
        return record.status

    async def propose(self, workflow_id: UUID, github: GitHub, folder: str) -> str:
        """Open a pull request with a finished run's code, and return its address.

        A run has at most one: asking again returns the same address.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
            NotAwaitingApprovalError: If the run is not finished, its files are gone,
                or its pull request is being opened right now.
            GitHubError: If GitHub refuses or does not answer.
        """
        record = self._record(workflow_id)
        if record.pull_request:
            return record.pull_request
        if record.status.status is not WorkflowStatus.COMPLETED:
            raise NotAwaitingApprovalError("Only a finished run has code to propose")
        if workflow_id in self._proposing:
            raise NotAwaitingApprovalError("The pull request is being opened already")
        proposal = to_pull_request(record, folder)
        if not proposal.files:
            raise NotAwaitingApprovalError("The files of this run are gone")
        self._proposing.add(workflow_id)
        try:
            record.pull_request = await github.open(proposal)
        finally:
            self._proposing.remove(workflow_id)
        record.log.add(EventKind.PROPOSED, PIPELINE[-1].node)
        self._save(record)
        return record.pull_request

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
        """Return every run that the server knows, the newest first."""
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
            role_models=record.role_models,
            running_stage=(
                record.log.running if record.status.status in _WORKING else None
            ),
            failure=record.failure,
            pull_request=record.pull_request,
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
        return self._record(workflow_id).trace.entries

    def log_text(self, workflow_id: UUID, number: int) -> LogText:
        """Return what one model call or tool run was given, and what came back.

        Raises:
            WorkflowNotFoundError: If the ID is unknown.
            LookupError: If the run has no such log entry.
        """
        return self._record(workflow_id).trace.text(number)

    def _waiting(self, workflow_id: UUID) -> RunRecord:
        record = self._record(workflow_id)
        if record.status.status is not WorkflowStatus.APPROVAL_NEEDED:
            raise NotAwaitingApprovalError(
                f"Workflow is {record.status.status.value}, not waiting for approval"
            )
        return record

    async def shutdown(self) -> None:
        """Interrupt running workflows, wait until they have stopped, and save them."""
        tasks = [r.task for r in self._records.values() if r.task and not r.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._archive:
            self._archive.close()
            self._archive = None

    def _record(self, workflow_id: UUID) -> RunRecord:
        try:
            record = self._records[workflow_id]
        except KeyError:
            raise WorkflowNotFoundError(f"No workflow {workflow_id}") from None
        if self._archive:
            self._archive.read_texts(record)
        return record

    def _controller(self, record: RunRecord) -> OrchestrationController:
        """Return the run's controller, and build it again after a restart."""
        if record.controller is None:
            if not (Path(self._settings.workspace_dir) / record.id).is_dir():
                raise NotAwaitingApprovalError(
                    "The working files of this run are gone, so it cannot go on"
                )
            factory = self._rebuild(
                demo=record.demo, models=record.models, role_models=record.role_models
            )
            try:
                controller = factory(record.id)
            except ConfigurationError as e:
                # For example, the key of its provider was taken away.
                raise NotAwaitingApprovalError(f"This run cannot go on: {e}") from e
            texts = {
                e.number: record.trace.text(e.number) for e in record.trace.entries
            }
            controller.trace.restore(record.trace.entries, texts)
            record.controller, record.trace = controller, controller.trace
            self._watch_steps(record)
        return record.controller

    def _watch_steps(self, record: RunRecord) -> None:
        record.trace.on_step_end = lambda: self._save(record)

    def _save(self, record: RunRecord) -> None:
        if self._archive:
            self._archive.save(record)

    def _interrupt(self, record: RunRecord, at: datetime | None = None) -> None:
        """Mark that the server stopped while the run was at work."""
        for step in record.trace.entries:
            if step.seconds is None:
                step.state = LogState.FAILED
                step.note = "The server stopped before it finished"
        stage = record.log.running or PIPELINE[0].node
        record.log.add(EventKind.INTERRUPTED, stage, at=at)
        self._set(record, status=WorkflowStatus.INTERRUPTED)

    def _follow(self, record: RunRecord, states: AsyncIterator[WorkflowState]) -> None:
        record.task = asyncio.create_task(self._consume(record, states))

    async def _consume(
        self, record: RunRecord, states: AsyncIterator[WorkflowState]
    ) -> None:
        try:
            if record.restore and record.controller and record.state:
                await record.controller.restore(record.state, record.node)
            record.restore = False
            async for state in states:
                self._apply(record, state)
        except asyncio.CancelledError:
            if record.status.completed_at is None:
                if self._archive:
                    self._interrupt(record)
                else:
                    self._finish(record, WorkflowStatus.CANCELLED)
            raise
        except Exception as e:
            # Task boundary: record the failure, or it would be lost with the task.
            logger.exception("workflow_failed", workflow_id=record.id)
            record.failure = _explain(e)
            stage = record.log.running or record.status.current_agent
            record.log.running = None
            record.log.add(EventKind.FAILED, stage, [record.failure])
            self._finish(record, WorkflowStatus.FAILED)

    def _apply(self, record: RunRecord, state: WorkflowState) -> None:
        """Copy the graph's state into the API status."""
        if state["current_phase"] != "paused":
            repaired = record.log.running == DEVIATION_NODE
            record.node = DEVIATION_NODE if repaired else state["current_task"]
            record.state = state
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

    def _finish(self, record: RunRecord, status: WorkflowStatus) -> None:
        workflows_completed_total.labels(status=status.value).inc()
        self._set(record, status=status, completed_at=datetime.now(UTC))

    def _set(self, record: RunRecord, **changes: object) -> None:
        record.status = record.status.model_copy(
            update={**changes, "updated_at": datetime.now(UTC)}
        )
        self._save(record)


def _explain(error: Exception) -> str:
    """Say why a run failed, without details that only belong in the server's log."""
    if isinstance(error, BudgetExhaustedError):
        return "The run used up its budget."
    if isinstance(error, InfiniteLoopDetectedError):
        return "The agents kept sending the work around in circles."
    if isinstance(error, LLMProviderError):
        code = error.details.get("status_code")
        reasons = {401: "the key was refused", 403: "the key was refused"}
        reasons[402] = "the credit of the key is used up"
        reasons[429] = "the limit or the credit of the key is used up"
        reasons[503] = "the model is busy, so try again in a few minutes"
        reason = reasons.get(code) if isinstance(code, int) else None
        return f"{PROVIDER_SILENT}: {reason or 'the red line in the logs says why'}."
    return "Something went wrong in the app. The server log has the reason."


@lru_cache(maxsize=1)
def get_workflow_service() -> WorkflowService:
    """Return the process-wide service; tests override this dependency."""
    return WorkflowService(
        settings,
        lambda workflow_id: build_controller(
            settings, workflow_id, budget_guard=shared_budget_guard()
        ),
        rebuild,
    )
