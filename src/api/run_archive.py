"""Keep runs in a file, and bring them back after a restart."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import structlog
from pydantic import BaseModel, ValidationError

from src.api.run_log import RunLog
from src.api.schemas import FileRevision, RunEvent, WorkflowStatusResponse
from src.observability.trace import LogEntry, LogText, Trace
from src.orchestration.controller import OrchestrationController
from src.orchestration.state import WorkflowState
from src.storage.run_store import RunStore
from src.storage.workspace import Workspace

logger = structlog.get_logger()


@dataclass
class RunRecord:
    """Everything that the server knows about one run."""

    status: WorkflowStatusResponse
    request: str
    log: RunLog
    trace: Trace
    demo: bool = False
    models: tuple[str, str] = ("", "")
    role_models: dict[str, str] = field(default_factory=dict)
    failure: str | None = None
    pull_request: str | None = None
    passed: list[str] = field(default_factory=list)
    # The graph after its last finished stage, and the node that finished.
    state: WorkflowState | None = None
    node: str = ""
    # A run from before a restart gets its controller when it goes on.
    controller: OrchestrationController | None = None
    restore: bool = False  # The graph still has to get ``state`` back
    task: asyncio.Task[None] | None = None

    @property
    def id(self) -> str:
        """The run's ID as text."""
        return str(self.status.workflow_id)


class _Document(BaseModel):
    """A run as it is saved, without its files and its long texts."""

    status: WorkflowStatusResponse
    request: str
    demo: bool
    models: tuple[str, str]
    # Missing in runs from before each role could have its own
    role_models: dict[str, str] = {}
    failure: str | None
    pull_request: str | None = None
    passed: list[str]
    state: dict[str, Any] | None
    node: str
    running: str | None
    events: list[RunEvent]
    steps: list[LogEntry]


@dataclass
class _Saved:
    """How much of a run is in the file already."""

    events: int = 0
    texts: set[int] = field(default_factory=set)


class RunArchive:
    """Translate between runs and what ``RunStore`` keeps."""

    def __init__(self, store: RunStore, workspaces: Path) -> None:
        self._store = store
        self._workspaces = workspaces
        self._saved: dict[str, _Saved] = {}
        self._unread: set[str] = set()

    def save(self, record: RunRecord) -> None:
        """Save what changed. A failure is logged, and does not stop the run.

        Whatever could not be saved is tried again the next time.
        """
        saved = self._saved.setdefault(record.id, _Saved())
        ended = [
            step.number
            for step in record.trace.entries
            if step.seconds is not None and step.number not in saved.texts
        ]
        texts = [(n, record.trace.text(n)) for n in ended]
        events = len(record.log.events)
        try:
            self._store.save(
                record.id,
                _to_document(record).model_dump_json(),
                files=[
                    (path, revision.event, revision.text)
                    for path, revisions in record.log.files.items()
                    for revision in revisions
                    if revision.event >= saved.events
                ],
                texts=[(n, text.given, text.result) for n, text in texts],
            )
        except (sqlite3.Error, ValueError):
            logger.exception("run_not_saved", workflow_id=record.id)
            return
        saved.events = events
        saved.texts.update(ended)

    def load(self) -> list[RunRecord]:
        """Return every saved run, the oldest first, without files and long texts."""
        records = []
        for text in self._store.documents():
            try:
                document = _Document.model_validate_json(text)
            except ValidationError:
                logger.exception("saved_run_unreadable")
                continue
            record = self._to_record(document)
            self._saved[record.id] = _Saved(events=len(document.events))
            self._unread.add(record.id)
            records.append(record)
        return records

    def read_texts(self, record: RunRecord) -> None:
        """Bring back the files and long texts of a run, if that is still to do."""
        if record.id not in self._unread:
            return
        for path, event, text in self._store.files(record.id):
            revision = FileRevision(event=event, text=text)
            record.log.files.setdefault(path, []).append(revision)
        texts = {
            number: LogText(given=given, result=result)
            for number, given, result in self._store.texts(record.id)
        }
        record.trace.restore(record.trace.entries, texts)
        self._saved[record.id].texts = set(texts)
        self._unread.remove(record.id)

    def problem(self) -> str | None:
        """Say why nothing can be saved, or None if it can."""
        return self._store.problem()

    def close(self) -> None:
        """Close the file."""
        self._store.close()

    def _to_record(self, document: _Document) -> RunRecord:
        status = document.status
        log = RunLog(
            Workspace(self._workspaces / str(status.workflow_id)), status.created_at
        )
        log.restore(
            document.events,
            document.running,
            tokens=status.budget_used_tokens,
            cost=status.budget_used_cost,
        )
        trace = Trace()
        trace.restore(document.steps)
        return RunRecord(
            status=status,
            request=document.request,
            log=log,
            trace=trace,
            demo=document.demo,
            models=document.models,
            role_models=document.role_models,
            failure=document.failure,
            pull_request=document.pull_request,
            passed=document.passed,
            state=cast("WorkflowState | None", document.state),
            node=document.node,
            restore=True,
        )


def spent_since(records: list[RunRecord], start: datetime) -> float:
    """Return what the model calls of these runs have cost since then, in USD."""
    return sum(
        step.cost_usd or 0.0
        for record in records
        for step in record.trace.entries
        if step.at >= start
    )


def _to_document(record: RunRecord) -> _Document:
    return _Document(
        status=record.status,
        request=record.request,
        demo=record.demo,
        models=record.models,
        role_models=record.role_models,
        failure=record.failure,
        pull_request=record.pull_request,
        passed=record.passed,
        state=cast("dict[str, Any] | None", record.state),
        node=record.node,
        running=record.log.running,
        events=record.log.events,
        steps=record.trace.entries,
    )
