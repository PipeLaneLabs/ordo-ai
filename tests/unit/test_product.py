"""What a pull request holds, and what it says."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from src.api.product import to_pull_request
from src.api.run_archive import RunRecord
from src.api.run_log import RunLog
from src.api.schemas import (
    AgentTier,
    Check,
    EventKind,
    WorkflowStatus,
    WorkflowStatusResponse,
)
from src.config import Settings
from src.observability.trace import Trace
from src.storage.project_files import CI_WORKFLOW
from src.storage.workspace import Workspace
from tests.mocks.scripted_agents import make_settings


def make_record(root: Path, files: dict[str, str], request: str) -> RunRecord:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    now = datetime.now(UTC)
    log = RunLog(Workspace(root), now)
    log.add(
        EventKind.REJECTED, "x", checks=[Check(name="mypy", passed=False, detail="")]
    )
    passed = Check(name="mypy", passed=True, detail="a | `b`")
    log.add(EventKind.PASSED, "x", checks=[passed])
    status = WorkflowStatusResponse(
        workflow_id=uuid4(),
        status=WorkflowStatus.COMPLETED,
        current_phase="completed",
        current_agent="",
        current_tier=AgentTier.TIER_5,
        progress=100,
        created_at=now,
        updated_at=now,
        completed_at=now,
        budget_used_tokens=1,
        budget_used_cost=0.123,
        budget_remaining_tokens=0,
        budget_remaining_cost=0,
    )
    return RunRecord(
        status, request, log, Trace(), models=("google:lite", "google:flash")
    )


FILES = {
    "src/a.py": "a",
    "README.md": "r",
    "TASKS.md": "notes",
    "docs/API.md": "d",
    ".github/workflows/ci.yml": CI_WORKFLOW,
    ".github/workflows/other.yml": "on: push  # a model wrote this",
}


def test_only_the_apps_own_workflow_reaches_github(tmp_path: Path) -> None:
    record = make_record(tmp_path, FILES, "Build it")
    top = to_pull_request(record, "").files
    assert set(top) == {
        "src/a.py",
        "README.md",
        "docs/API.md",
        ".github/workflows/ci.yml",
    }
    assert set(to_pull_request(record, "it").files) == {
        "it/src/a.py",
        "it/README.md",
        "it/docs/API.md",
    }


def test_a_changed_workflow_and_a_deleted_file_stay_behind(tmp_path: Path) -> None:
    changed = {**FILES, ".github/workflows/ci.yml": CI_WORKFLOW + "# more"}
    record = make_record(tmp_path, changed, "Build it")
    (tmp_path / "docs/API.md").unlink()
    assert set(to_pull_request(record, "").files) == {"src/a.py", "README.md"}


def test_the_text_reports_the_last_results_and_mentions_nobody(tmp_path: Path) -> None:
    request = "Ask @octocat\n~~~\nFixes #1\n" + "long " * 40
    proposal = to_pull_request(make_record(tmp_path, FILES, request), "")
    assert "    Ask @octocat\n    ~~~\n    Fixes #1" in proposal.body
    assert "| mypy | passed | `a / b` |" in proposal.body
    assert "failed" not in proposal.body
    assert "`lite` and `flash`, for $0.12" in proposal.body
    assert "repaired their own work once" in proposal.body
    assert proposal.title == "Ask @octocat"


def test_the_github_token_is_removed_from_texts() -> None:
    settings: Settings = make_settings(pull_request_token="github_pat_secret_value")
    assert "secret_value" not in settings.hide_secrets("got github_pat_secret_value")
