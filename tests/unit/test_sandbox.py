"""The sandbox, tried with real programs that attempt to leave it."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from src.config import Settings, settings
from src.exceptions import ConfigurationError
from src.orchestration.factory import require_sandbox
from src.storage import sandbox
from src.storage.workspace import CommandResult, Workspace

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="needs Linux")

REPOSITORY = Path(__file__).parents[2]


async def attempt(root: Path, code: str, *args: str) -> CommandResult:
    """Run a program the way that every tool runs."""
    return await Workspace(root).run([sys.executable, "-c", code, *args], 20)


def test_this_computer_can_run_the_sandbox() -> None:
    assert sandbox.problem() is None


async def test_a_tool_can_work_in_its_workspace(tmp_path: Path) -> None:
    result = await attempt(
        tmp_path,
        "import asyncio, pathlib, tempfile\n"
        "pathlib.Path('folder').mkdir()\n"
        "pathlib.Path('folder/a').write_text('x')\n"
        "pathlib.Path('folder/a').rename('b')\n"
        "tempfile.NamedTemporaryFile().write(b'x')\n"
        "asyncio.run(asyncio.sleep(0))\n",
    )

    assert result["return_code"] == 0, result["stderr"]
    assert (tmp_path / "b").read_text() == "x"


@pytest.mark.parametrize(
    "code",
    [
        "open(sys.argv[1] + '/pyproject.toml')",
        "os.listdir(sys.argv[1])",
        "open('/etc/passwd')",
        "open('/proc/' + sys.argv[2] + '/environ')",
        "open(sys.argv[3] + '/planted', 'w')",
        "os.truncate(sys.argv[3] + '/neighbour', 0)",
        "os.remove(sys.argv[3] + '/neighbour')",
        "os.link(sys.argv[3] + '/neighbour', 'mine')",
        "os.symlink(sys.argv[3] + '/neighbour', 'mine'); open('mine')",
        "socket.socket()",
        "socket.socket(socket.AF_UNIX)",
        "socket.socket(socket.AF_INET, socket.SOCK_DGRAM)",
        "os.kill(int(sys.argv[2]), 0)",
        "os.setsid()",
        "subprocess.run([sys.executable, '-c', 'open(\"/etc/passwd\")'], check=True)",
    ],
)
async def test_a_program_cannot_leave(tmp_path: Path, code: str) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    neighbour = tmp_path / "neighbour"
    neighbour.write_text("belongs to another run")

    result = await attempt(
        root,
        f"import os, socket, subprocess, sys\n{code}",
        str(REPOSITORY),
        str(os.getpid()),
        str(tmp_path),
    )

    assert result["return_code"] == 1
    refusals = ("not permitted", "denied", "cross-device link")
    assert any(refusal in result["stderr"] for refusal in refusals), result["stderr"]
    assert neighbour.read_text() == "belongs to another run"
    assert not (tmp_path / "planted").exists()


async def test_memory_is_limited(tmp_path: Path) -> None:
    result = await attempt(tmp_path, "bytearray(5 * 1024**3)")

    assert "MemoryError" in result["stderr"]


async def test_nothing_runs_on_after_the_tool(tmp_path: Path) -> None:
    result = await attempt(
        tmp_path,
        "import subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c',"
        ' \'import time; time.sleep(1); open("late", "w")\'],'
        " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n",
    )

    assert result["return_code"] == 0
    await asyncio.sleep(1.5)
    assert not (tmp_path / "late").exists()


def test_older_kernels_also_protect_other_processes() -> None:
    """Without Landlock's own rule, only the program itself can be signalled."""
    code = (
        "import ctypes, os, sys\n"
        "from src.storage import sandbox\n"
        "libc = ctypes.CDLL(None, use_errno=True)\n"
        "libc.prctl(38, 1, 0, 0, 0)\n"
        "sandbox._limit_calls(libc, signals_are_limited=False)\n"
        "os.kill(os.getpid(), 0)\n"
        "print('itself')\n"
        "os.kill(os.getppid(), 0)\n"
    )
    result = subprocess.run(  # noqa: S603 - a fixed program
        [sys.executable, "-c", code],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.stdout == "itself\n"
    assert "Operation not permitted" in result.stderr


async def test_a_tool_does_not_run_without_the_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = tmp_path / "launcher.py"
    source = Path(sandbox.__file__).read_text(encoding="utf-8")
    broken.write_text(
        source.replace("_OLDEST_LANDLOCK, ", "_OLDEST_LANDLOCK = 99\n_, ")
    )
    monkeypatch.setattr(sandbox, "__file__", str(broken))

    result = await attempt(tmp_path, "open('ran', 'w')")

    assert result["return_code"] == -1
    assert "Linux 6.2 or later" in result["stderr"]
    assert not (tmp_path / "ran").exists()


def test_no_workflow_starts_without_the_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sandbox, "problem", lambda: "it needs Linux")

    with pytest.raises(ConfigurationError, match="it needs Linux"):
        require_sandbox(settings)
    require_sandbox(settings.model_copy(update={"sandbox": "off"}))


def test_production_cannot_turn_the_sandbox_off() -> None:
    changes: dict[str, Any] = {"environment": "production", "sandbox": "off"}
    with pytest.raises(ValueError, match="not allowed in production"):
        Settings(**(settings.model_dump() | changes))
