"""Turn a finished run into a pull request: which files, and what to say of them."""

from __future__ import annotations

import textwrap

from src.api.github import PullRequest
from src.api.run_archive import RunRecord
from src.api.schemas import Check, EventKind
from src.llm import catalog
from src.storage.project_files import CI_WORKFLOW

_CI = ".github/workflows/ci.yml"
_TITLE_LENGTH = 72


def to_pull_request(record: RunRecord, folder: str) -> PullRequest:
    """Describe the run's product with only what was measured.

    Args:
        record: A finished run.
        folder: Folder of the repository for the files, or empty for the top one.
    """
    files = _files(record.log.current_files(), folder)
    title = textwrap.shorten(
        record.request.strip().splitlines()[0], _TITLE_LENGTH, placeholder="…"
    )
    return PullRequest(
        branch=f"ordo/{record.id[:8]}",
        title=title,
        body=_body(record, len(files)),
        files=files,
    )


def _files(files: dict[str, str], folder: str) -> dict[str, str]:
    """Pick the product, without the notes that the agents wrote for each other.

    GitHub runs whatever is in ``.github``, with rights in the repository. So the only
    file from there is the one that this app writes itself, and only where it works.
    """
    chosen = {}
    for path, text in files.items():
        is_note = "/" not in path and path.endswith(".md") and path != "README.md"
        if is_note or path.startswith(".github/"):
            continue
        chosen[f"{folder}/{path}" if folder else path] = text
    if not folder and files.get(_CI) == CI_WORKFLOW:
        chosen[_CI] = CI_WORKFLOW
    return chosen


def _body(record: RunRecord, count: int) -> str:
    checks: dict[str, Check] = {
        check.name: check for event in record.log.events for check in event.checks
    }
    repairs = sum(event.kind is EventKind.REJECTED for event in record.log.events)
    results = [
        f"| {check.name} | {'passed' if check.passed else 'failed'} "
        f"| {_code(check.detail)} |"
        for check in checks.values()
    ]
    if record.demo:
        made_by = "This is the scripted demo: no model was asked, and it cost nothing."
    else:
        used = map(catalog.model_name, [*record.models, *record.role_models.values()])
        models = " and ".join(f"`{name}`" for name in dict.fromkeys(used))
        cost = record.status.budget_used_cost
        made_by = f"Written by {models}, for ${cost:.2f} at list prices."
    return "\n".join(
        [
            "## Request",
            "",
            # As code, so that nothing in it mentions a person or closes an issue.
            textwrap.indent(record.request.strip(), "    "),
            "",
            "## Checks",
            "",
            "These tools ran on the code before a person approved it.",
            "",
            "| Tool | Result | Detail |",
            "|---|---|---|",
            *results,
            "",
            (
                f"{count} files. The agents repaired their own work {repairs} times."
                if repairs != 1
                else f"{count} files. The agents repaired their own work once."
            ),
            "",
            f"{made_by} Read it as you would read a stranger's code.",
            "",
            "Opened with [Ordo](https://github.com/PipeLaneLabs/ordo-ai).",
        ]
    )


def _code(text: str) -> str:
    cleaned = text.replace("`", "").replace("|", "/").strip()
    return f"`{cleaned}`" if cleaned else ""
