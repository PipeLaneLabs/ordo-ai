"""Isolated working directory for the files and tools of one workflow.

Agents write model-generated content and run tools over it. Both are untrusted, so
every path is confined to the workspace root and every process runs there without
the application's secrets in its environment.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path, PureWindowsPath
from typing import TypedDict

import structlog

from src.exceptions import FileGenerationError
from src.observability.trace import LogKind, StageTrace, Trace
from src.storage.project_files import GITIGNORE, pyproject

logger = structlog.get_logger()

TOOL_TIMEOUT_SECONDS = 120

_SKIPPED_FOLDERS = frozenset(
    {".git", ".venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
)
_SKIPPED_FILES = frozenset({".coverage", "coverage.xml", "coverage.json"})

# Everything else, API keys and passwords included, is withheld from tools.
_MAX_TEXT_BYTES = 200_000

_SAFE_ENV_VARS = (
    "PATH",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
)


class CommandResult(TypedDict):
    """Outcome of one tool run; ``return_code`` is -1 if it could not finish."""

    command: str
    return_code: int
    stdout: str
    stderr: str


class Workspace:
    """Confine file access and tool execution to one directory.

    Attributes:
        root: Directory that holds the workflow's files. A relative root is resolved
            on each use, so it follows the current directory.
    """

    def __init__(self, root: Path, trace: StageTrace | None = None) -> None:
        """Use a directory that exists; ``create`` also makes and configures it.

        Args:
            root: Directory that holds the workflow's files.
            trace: Records the tool runs for people to read (default: kept nowhere).
        """
        self.root = root
        self._trace = trace or Trace().for_stage("")

    @classmethod
    def create(cls, root: Path) -> Workspace:
        """Create the directory with its own tool configuration and return it."""
        root.mkdir(parents=True, exist_ok=True)
        config = root / "pyproject.toml"
        if not config.exists():
            # Also stops tools from finding this repository's own configuration.
            config.write_text(pyproject(root), encoding="utf-8")
            (root / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
        return cls(root)

    def resolve(self, name: str) -> Path:
        """Return the path of a workspace file.

        Args:
            name: Path relative to the workspace root.

        Raises:
            FileGenerationError: If the path is empty or leaves the workspace.
        """
        # PureWindowsPath also catches "C:\\x" and "\\x" when running on Linux.
        if not name.strip() or PureWindowsPath(name).drive:
            raise FileGenerationError(name, "not a relative workspace path")
        candidate = self.root / name
        if not candidate.resolve().is_relative_to(self.root.resolve()):
            raise FileGenerationError(name, "path is outside the workspace")
        return candidate

    def text_files(self) -> dict[str, str]:
        """Return every readable text file by its path, without caches and links."""
        found = {}
        for folder, folders, names in os.walk(self.root):
            folders[:] = [
                name
                for name in sorted(folders)
                if name not in _SKIPPED_FOLDERS and not name.endswith(".egg-info")
            ]
            for name in sorted(names):
                path = Path(folder, name)
                if name in _SKIPPED_FILES or path.is_symlink():
                    continue
                try:
                    if path.stat().st_size > _MAX_TEXT_BYTES:
                        continue
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                found[path.relative_to(self.root).as_posix()] = self.hide_root(text)
        return found

    def hide_root(self, text: str) -> str:
        """Remove this computer's own directories from a text."""
        for root in {str(self.root.resolve()), str(self.root)} - {"."}:
            text = text.replace(root, ".")
        return text.replace(str(Path.home()), "~")

    async def run(
        self,
        args: list[str],
        timeout_seconds: float = TOOL_TIMEOUT_SECONDS,
        import_src: bool = False,
    ) -> CommandResult:
        """Run a tool in the workspace, without a shell, and capture its output.

        A tool that cannot start or exceeds the timeout yields return code -1, so a
        caller that checks for zero treats it as a failure.

        Args:
            args: The program and its arguments.
            timeout_seconds: How long it may run.
            import_src: Make the generated packages importable. Only for running the
                product itself: a generated module could otherwise replace one that
                a checking tool imports.
        """
        command = " ".join(args)
        with self._trace.record(
            LogKind.TOOL, command.replace(sys.executable, "python")
        ) as step:
            result = await self._execute(command, args, timeout_seconds, import_src)
            step.finish(
                "\n".join(filter(None, (result["stdout"], result["stderr"]))),
                failed=result["return_code"] != 0,
                exit_code=result["return_code"],
            )
        return result

    async def _execute(
        self, command: str, args: list[str], timeout_seconds: float, import_src: bool
    ) -> CommandResult:
        env = {k: os.environ[k] for k in _SAFE_ENV_VARS if k in os.environ}
        env["PYTHONIOENCODING"] = "utf-8"
        if import_src:
            env["PYTHONPATH"] = str((self.root / "src").resolve())
        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                cwd=self.root,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as e:
            logger.warning("tool_start_failed", command=command, error=str(e))
            return _failed(command, str(e))

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=timeout_seconds
            )
        except TimeoutError:
            logger.warning("tool_timed_out", command=command, seconds=timeout_seconds)
            return _failed(command, f"Timed out after {timeout_seconds} seconds")
        finally:
            # Also when the workflow is stopped: the tool must not run on without it.
            if process.returncode is None:
                process.kill()
                await process.wait()

        return {
            "command": command,
            "return_code": process.returncode or 0,
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"),
        }


def _failed(command: str, reason: str) -> CommandResult:
    return {"command": command, "return_code": -1, "stdout": "", "stderr": reason}
