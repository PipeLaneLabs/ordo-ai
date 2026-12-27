"""Read generated tests from a reply, run them, and explain a failure."""

from __future__ import annotations

import re
import sys

from src.storage.project_files import packages
from src.storage.workspace import CommandResult, Workspace

MAX_OUTPUT = 4000

# The part of pytest's output that explains what failed.
_FAILURES = re.compile(
    r"^=+ (?:FAILURES|ERRORS) =+\n(.*?)(?=^=+ (?:tests coverage|short test summary))",
    re.DOTALL | re.MULTILINE,
)


async def run_tests(workspace: Workspace, *args: str) -> CommandResult:
    """Run pytest on the generated code."""
    # Without this file, an installed package named "src", such as this app itself,
    # is imported instead of generated modules that lie directly in src/.
    if (workspace.root / "src").is_dir() and not packages(workspace.root):
        workspace.resolve("src/__init__.py").touch()
    return await workspace.run(
        # Two test files in different folders may have the same name.
        [sys.executable, "-m", "pytest", *args, "--import-mode=importlib"],
        import_src=True,
    )


def explain(results: CommandResult) -> str:
    """Return the part of a failed run that an agent can act on."""
    output = results["stdout"] or results["stderr"]
    failures = _FAILURES.search(output)
    return (failures[1] if failures else output[-MAX_OUTPUT:]).strip()[:MAX_OUTPUT]
