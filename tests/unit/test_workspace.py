"""Generated files and tools stay inside the workspace and see no secrets."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from src.exceptions import FileGenerationError
from src.storage.workspace import Workspace


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace.create(tmp_path / "wf")


@pytest.mark.parametrize(
    "name",
    ["", "  ", "../x.py", "src/../../x.py", "/etc/passwd", "C:\\x.py", "C:x.py"],
)
def test_paths_outside_the_workspace_are_refused(
    workspace: Workspace, name: str
) -> None:
    with pytest.raises(FileGenerationError):
        workspace.resolve(name)


def test_relative_path_resolves_inside(workspace: Workspace) -> None:
    assert workspace.resolve("src/a.py") == workspace.root / "src" / "a.py"


def test_create_keeps_an_existing_tool_configuration(workspace: Workspace) -> None:
    config = workspace.root / "pyproject.toml"
    config.write_text("[tool.black]\n", encoding="utf-8")

    Workspace.create(workspace.root)

    assert config.read_text(encoding="utf-8") == "[tool.black]\n"


async def test_tools_run_in_the_workspace_without_secrets(
    workspace: Workspace,
) -> None:
    # conftest puts OPENROUTER_API_KEY in this process's environment.
    script = "import os; print(os.getcwd()); print(os.getenv('OPENROUTER_API_KEY'))"

    result = await workspace.run([sys.executable, "-c", script])

    cwd, key = result["stdout"].split("\n")[:2]
    assert result["return_code"] == 0
    assert Path(cwd.strip()) == workspace.root
    assert key.strip() == "None"


@pytest.mark.parametrize("code", [1, 3])
async def test_exit_code_and_stderr_are_reported(
    workspace: Workspace, code: int
) -> None:
    script = f"import sys; print('bad', file=sys.stderr); sys.exit({code})"

    result = await workspace.run([sys.executable, "-c", script])

    assert result["return_code"] == code
    assert "bad" in result["stderr"]


async def test_slow_or_missing_tool_is_a_failure(workspace: Workspace) -> None:
    slow = await workspace.run(
        [sys.executable, "-c", "import time; time.sleep(30)"], timeout_seconds=0.2
    )
    missing = await workspace.run(["no-such-tool"])

    assert (slow["return_code"], missing["return_code"]) == (-1, -1)
    assert "Timed out" in slow["stderr"]
