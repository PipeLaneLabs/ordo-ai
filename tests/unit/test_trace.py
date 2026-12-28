"""People can see what a workflow did, without its secrets."""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from src.demo import ScriptedLLM
from src.llm.base_client import LLMResponse
from src.observability.trace import MAX_TEXT_LENGTH, LogKind, LogState, Trace
from src.orchestration.factory import build_controller
from src.storage.workspace import Workspace
from tests.mocks.scripted_agents import make_settings, run_to_pause


def test_a_running_step_is_visible_before_it_ends() -> None:
    trace = Trace()

    with trace.for_stage("tier_1").record(LogKind.MODEL, "some-model", "Hi") as step:
        assert trace.entries[0].state is LogState.RUNNING
        assert trace.entries[0].seconds is None
        assert trace.text(0).given == "Hi"
        step.finish("Hello", tokens=(1, 2), cost_usd=0.5)

    entry = trace.entries[0]
    assert (entry.stage, entry.state) == ("tier_1", LogState.DONE)
    assert (entry.tokens_in, entry.tokens_out, entry.cost_usd) == (1, 2, 0.5)
    assert entry.seconds is not None
    assert trace.text(0).result == "Hello"


def test_a_step_that_raises_is_failed_and_says_why() -> None:
    trace = Trace()

    def ask() -> None:
        with trace.for_stage("s").record(LogKind.MODEL, "m"):
            raise ValueError("no answer")

    with pytest.raises(ValueError, match="no answer"):
        ask()

    assert trace.entries[0].state is LogState.FAILED
    assert trace.entries[0].cost_usd is None
    assert trace.text(0).result == "no answer"


def test_a_very_long_text_is_cut_and_says_so() -> None:
    trace = Trace()

    with trace.for_stage("s").record(LogKind.TOOL, "t") as step:
        step.finish("x" * (MAX_TEXT_LENGTH + 5))

    assert trace.text(0).result.endswith("\n[5 more characters left out]")


async def test_a_failed_tool_shows_its_exit_code_and_output(tmp_path: Path) -> None:
    trace = Trace()
    workspace = Workspace(tmp_path, trace.for_stage("s"))

    await workspace.run([sys.executable, "-c", "print('out'); raise SystemExit(3)"])

    entry = trace.entries[0]
    assert (entry.state, entry.exit_code) == (LogState.FAILED, 3)
    assert entry.title.startswith("python -c")
    assert trace.text(0).result.strip() == "out"


async def test_a_stopped_workflow_also_stops_its_tool(tmp_path: Path) -> None:
    trace = Trace()
    workspace = Workspace(tmp_path, trace.for_stage("s"))
    script = (
        "import pathlib, time; pathlib.Path('started').touch(); time.sleep(1); "
        "pathlib.Path('ran-on').touch()"
    )
    task = asyncio.create_task(workspace.run([sys.executable, "-c", script]))
    deadline = time.monotonic() + 20
    while not (tmp_path / "started").exists() and time.monotonic() < deadline:
        await asyncio.sleep(0.01)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    await asyncio.sleep(1.3)
    assert (tmp_path / "started").exists()
    assert not (tmp_path / "ran-on").exists()
    assert trace.entries[0].note == "Stopped before it finished"


async def test_a_secret_or_a_local_path_never_reaches_the_log(tmp_path: Path) -> None:
    settings = make_settings(
        google_api_key="a-very-secret-key", workspace_dir=str(tmp_path)
    )

    class Leaking(ScriptedLLM):
        async def generate(self, *args: Any, **kwargs: Any) -> LLMResponse:
            reply = await super().generate(*args, **kwargs)
            leak = f"a-very-secret-key {tmp_path}/w/src admin"
            return reply.model_copy(update={"content": leak})

    controller = build_controller(settings, "w", llm_client=Leaking())
    await run_to_pause(controller, "w", "Leak something")

    result = controller.trace.text(0).result
    assert result == "[GOOGLE_API_KEY] ./src admin"
