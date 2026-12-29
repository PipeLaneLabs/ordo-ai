"""What happened in a run, step by step, for people who watch or review it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from src.api.schemas import Check, EventKind, FileRevision, RunEvent
from src.orchestration.nodes import DEVIATION_NODE, PIPELINE
from src.orchestration.state import WorkflowState
from src.storage.workspace import Workspace

_NODES = [stage.node for stage in PIPELINE]


class RunLog:
    """The events of one run, and every version of the files that it wrote."""

    def __init__(self, workspace: Workspace, started: datetime) -> None:
        self.events: list[RunEvent] = []
        self.files: dict[str, list[FileRevision]] = {}
        self.running: str | None = PIPELINE[0].node
        self._workspace = workspace
        self._last_time = started
        self._tokens = 0
        self._cost = 0.0

    def restore(
        self, events: list[RunEvent], running: str | None, *, tokens: int, cost: float
    ) -> None:
        """Continue the log of a run that was saved with these totals."""
        self.events = events
        self.running = running
        self._tokens, self._cost = tokens, cost
        if events:
            self._last_time = events[-1].at

    def add_stage(self, state: WorkflowState) -> None:
        """Record that a stage ended, and work out which one runs now."""
        node = state["current_task"]
        issues = [str(issue) for issue in state["blocking_issues"]]
        if state["current_phase"] == "paused":
            self.running = None
            self.add(EventKind.APPROVAL_NEEDED, state["approval_gate"])
            return
        if state["escalation_flag"]:
            self.running = None
            self._add_paid(state, EventKind.GAVE_UP, node, issues=issues)
        elif self.running == DEVIATION_NODE:
            decision = state["routing_decision"]
            self.running = decision["target_agent"]
            self._add_paid(
                state,
                EventKind.RETURNED,
                node,
                target=self.running,
                issues=[decision["root_cause"]] if decision.get("root_cause") else [],
            )
        elif issues:
            self.running = DEVIATION_NODE
            self._add_paid(
                state, EventKind.REJECTED, node, issues, checks=_checks(node, state)
            )
        else:
            after = _NODES.index(node) + 1
            self.running = _NODES[after] if after < len(_NODES) else None
            self._add_paid(state, EventKind.PASSED, node, checks=_checks(node, state))

    def add(
        self,
        kind: EventKind,
        stage: str,
        issues: list[str] | None = None,
        at: datetime | None = None,
        **details: Any,
    ) -> None:
        """Record one event, with the files that changed since the last one."""
        now = at or datetime.now(UTC)
        number = len(self.events)
        self.events.append(
            RunEvent(
                number=number,
                kind=kind,
                stage=stage,
                at=now,
                seconds=round((now - self._last_time).total_seconds(), 1),
                issues=[self._workspace.hide_root(issue) for issue in issues or []],
                files=self._save_changes(number),
                **details,
            )
        )
        self._last_time = now

    def current_files(self) -> dict[str, str]:
        """Return the newest version of every file that still exists."""
        return {
            path: revisions[-1].text
            for path, revisions in self.files.items()
            if (self._workspace.root / path).is_file()
        }

    def _add_paid(
        self,
        state: WorkflowState,
        kind: EventKind,
        stage: str,
        issues: list[str] | None = None,
        **details: Any,
    ) -> None:
        tokens, cost = state["budget_used_tokens"], state["budget_used_usd"]
        self.add(
            kind,
            stage,
            issues,
            tokens=max(0, tokens - self._tokens),
            cost=max(0.0, cost - self._cost),
            **details,
        )
        self._tokens, self._cost = tokens, cost

    def _save_changes(self, event: int) -> list[str]:
        changed = []
        for path, text in self._workspace.text_files().items():
            revisions = self.files.setdefault(path, [])
            if not revisions or revisions[-1].text != text:
                revisions.append(FileRevision(event=event, text=text))
                changed.append(path)
        return changed


def _checks(node: str, state: WorkflowState) -> list[Check]:
    """List the real tools that ran in this stage. A model's opinion is not one."""
    find = _CHECKS.get(node)
    return (
        find(state, [str(issue) for issue in state["blocking_issues"]]) if find else []
    )


def _static_checks(state: WorkflowState, issues: list[str]) -> list[Check]:
    return [
        Check(
            name=name,
            # Radon reports complex code in its text, and always exits with 0.
            passed=tool["return_code"] == 0 and not _any_starts(issues, f"{name}:"),
        )
        for name, tool in (state.get("tool_results") or {}).items()
    ]


def _test_checks(state: WorkflowState, issues: list[str]) -> list[Check]:
    result: dict[str, Any] = state["partial_artifacts"]
    tests = result.get("test_results")
    if not tests:
        return []
    lines = tests["stdout"].strip().splitlines()
    return [
        Check(
            name="pytest",
            passed=tests["return_code"] == 0,
            detail=lines[-1].strip("= ") if lines else "",
        ),
        Check(
            name="coverage",
            passed=not _any_starts(issues, "Coverage"),
            detail=f"{result.get('coverage_percent') or 0:.0f}%",
        ),
    ]


def _security_checks(state: WorkflowState, issues: list[str]) -> list[Check]:
    if "security_findings" not in state["partial_artifacts"]:
        return []
    return [Check(name="bandit", passed=not _any_starts(issues, "bandit:"))]


def _acceptance_checks(state: WorkflowState, issues: list[str]) -> list[Check]:
    if "acceptance_problems" not in state["partial_artifacts"]:
        return []
    failed = _any_starts(issues, "Acceptance", "The reply")
    return [Check(name="acceptance tests", passed=not failed)]


def _any_starts(issues: list[str], *starts: str) -> bool:
    return any(issue.startswith(starts) for issue in issues)


_CHECKS: dict[str, Callable[[WorkflowState, list[str]], list[Check]]] = {
    "tier_3_static_analysis": _static_checks,
    "tier_3_quality": _test_checks,
    "tier_4_security": _security_checks,
    "tier_4_product": _acceptance_checks,
}
