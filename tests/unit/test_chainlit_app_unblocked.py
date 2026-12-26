"""Unit tests for Chainlit app with a fake Chainlit module."""

from __future__ import annotations

import asyncio
import importlib
import sys
from types import ModuleType, SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch

import pytest

from src.api.workflow_service import WorkflowService
from tests.chainlit_stub import add_access_parts
from tests.mocks.scripted_agents import make_controller, make_settings


class _FakeUserSession:
    def __init__(self) -> None:
        self._data: dict[str, object] = {}

    def set(self, key: str, value: object) -> None:
        self._data[key] = value

    def get(self, key: str, default: object | None = None) -> object | None:
        return self._data.get(key, default)


class _FakeMessage:
    def __init__(self, content: str, store: list[str]) -> None:
        self.content = content
        self._store = store

    async def send(self) -> _FakeMessage:
        self._store.append(self.content)
        return self


def _make_fake_chainlit() -> ModuleType:
    sent_messages: list[str] = []
    sleep_calls: list[float] = []
    ask_response: dict[str, str | None] = {"value": "Build a sample API"}
    action_response: dict[str, str | None] = {"value": "start"}

    class _AskUserMessage:
        def __init__(self, content: str, timeout: int | None = None) -> None:
            self.timeout = timeout

        async def send(self) -> dict[str, str] | None:
            # The real class returns a StepDict, not a message object.
            answer = ask_response["value"]
            return None if answer is None else {"output": answer}

    class _AskActionMessage:
        def __init__(self, content: str, actions: list[Any], timeout: int) -> None:
            self.content = content

        async def send(self) -> dict[str, str] | None:
            sent_messages.append(self.content)
            answer = action_response["value"]
            return None if answer is None else {"name": answer}

    async def sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    def on_chat_start(func):
        return func

    def on_message(func):
        return func

    def on_chat_end(func):
        return func

    fake_cl: Any = ModuleType("chainlit")
    fake_cl.user_session = _FakeUserSession()
    fake_cl.Message = lambda content: _FakeMessage(content, sent_messages)
    fake_cl.AskUserMessage = _AskUserMessage
    fake_cl.AskActionMessage = _AskActionMessage
    fake_cl.Action = SimpleNamespace
    fake_cl.action_response = action_response
    fake_cl.on_chat_start = on_chat_start
    fake_cl.on_message = on_message
    fake_cl.on_chat_end = on_chat_end
    fake_cl.sleep = sleep
    fake_cl.sent_messages = sent_messages
    fake_cl.sleep_calls = sleep_calls
    fake_cl.ask_response = ask_response
    add_access_parts(fake_cl)
    return cast(ModuleType, fake_cl)


def _import_app(fake_cl: ModuleType) -> Any:
    sys.modules.pop("src.chainlit_app.app", None)
    sys.modules["chainlit"] = fake_cl
    return importlib.import_module("src.chainlit_app.app")


@pytest.mark.asyncio
async def test_on_chat_start_sends_welcome() -> None:
    fake_cl = _make_fake_chainlit()
    app = _import_app(fake_cl)

    await app.on_chat_start()

    assert fake_cl.user_session.get("session_id") is not None
    assert len(fake_cl.sent_messages) == 1
    assert "Welcome" in fake_cl.sent_messages[0]


@pytest.mark.asyncio
async def test_on_message_routes_start() -> None:
    fake_cl = _make_fake_chainlit()
    app = _import_app(fake_cl)

    fake_cl.user_session.set("session_id", "sess-1")
    message = SimpleNamespace(content="start workflow")

    with patch.object(app, "_handle_start_workflow", new=AsyncMock()) as handler:
        await app.on_message(message)

    handler.assert_called_once()


@pytest.mark.asyncio
async def test_handle_start_workflow_cancelled() -> None:
    fake_cl = _make_fake_chainlit()
    fake_cl.ask_response["value"] = None
    app = _import_app(fake_cl)

    await app._handle_start_workflow(SimpleNamespace(content="start"))

    assert "Workflow cancelled" in "".join(fake_cl.sent_messages)


@pytest.mark.asyncio
async def test_handle_check_status_no_workflow() -> None:
    fake_cl = _make_fake_chainlit()
    app = _import_app(fake_cl)

    await app._handle_check_status(SimpleNamespace(content="status"))

    assert "No active workflow" in "".join(fake_cl.sent_messages)


def _app_with_service(
    fake_cl: Any,
    overrides: dict[str, list[dict[str, Any] | Exception]] | None = None,
) -> Any:
    """Import the app on a real service with scripted agents and one approval gate."""
    app = _import_app(fake_cl)
    settings = make_settings(human_approval_tier_4=False, human_approval_final=True)

    def scripted(_id: str) -> Any:
        return make_controller(settings, overrides)[0]

    service = WorkflowService(settings, scripted)
    app.get_workflow_service = lambda: service
    app.controller_factory = lambda: scripted

    async def sleep(_seconds: float) -> None:
        await asyncio.sleep(0.001)

    fake_cl.sleep = sleep
    return app


@pytest.mark.asyncio
async def test_workflow_pauses_then_completes_after_approval() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl)

    await app._handle_start_workflow(SimpleNamespace(content="start"))
    assert "Approval Needed" in fake_cl.sent_messages[-1]

    await app._handle_check_status(SimpleNamespace(content="status"))
    assert "approval_needed" in fake_cl.sent_messages[-1]
    await app._handle_budget_query(SimpleNamespace(content="budget"))
    assert "| Tokens | 130 |" in fake_cl.sent_messages[-1]

    await app._handle_approval(SimpleNamespace(content="approve"))
    assert fake_cl.sent_messages[-1] == "# Workflow Completed"


@pytest.mark.asyncio
async def test_failed_workflow_is_never_shown_as_completed() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl, {"tier_2_planner": [RuntimeError("boom")]})

    await app._handle_start_workflow(SimpleNamespace(content="start"))

    assert "Workflow Failed" in fake_cl.sent_messages[-1]
    assert "Completed" not in "".join(fake_cl.sent_messages)


@pytest.mark.asyncio
async def test_reject_wins_over_approve_in_one_message() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl)
    await app._handle_start_workflow(SimpleNamespace(content="start"))

    await app._handle_approval(SimpleNamespace(content="reject, do not approve"))

    assert "Rejected" in fake_cl.sent_messages[-1]


@pytest.mark.asyncio
async def test_handle_generic_request_shows_help() -> None:
    fake_cl = _make_fake_chainlit()
    app = _import_app(fake_cl)

    await app._handle_generic_request(SimpleNamespace(content="help"))

    assert "Available Commands" in "".join(fake_cl.sent_messages)


@pytest.mark.asyncio
async def test_on_chat_end_runs() -> None:
    fake_cl = _make_fake_chainlit()
    app = _import_app(fake_cl)

    fake_cl.user_session.set("session_id", "sess-1")
    fake_cl.user_session.set("workflow_id", "wf-1")

    await app.on_chat_end()


@pytest.mark.asyncio
async def test_no_workflow_starts_without_a_usable_key() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl)

    async def refused() -> str:
        return "OpenRouter does not accept that key."

    app.key_problem = refused
    await app._handle_start_workflow(SimpleNamespace(content="start"))

    assert "does not accept that key" in fake_cl.sent_messages[-1]
    assert "Workflow Started" not in "".join(fake_cl.sent_messages)


REQUEST = SimpleNamespace(
    content="Write a new function that shows the status and cost, with tests"
)


@pytest.mark.asyncio
async def test_plain_request_starts_a_workflow_after_confirmation() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl)

    await app.on_message(REQUEST)

    assert "Start a workflow for this request?" in fake_cl.sent_messages[0]
    assert f"**Task:** {REQUEST.content}" in fake_cl.sent_messages[1]
    assert "Approval Needed" in fake_cl.sent_messages[-1]


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["cancel", None])
async def test_plain_request_starts_nothing_without_confirmation(
    answer: str | None,
) -> None:
    fake_cl: Any = _make_fake_chainlit()
    fake_cl.action_response["value"] = answer
    app = _app_with_service(fake_cl)

    await app.on_message(REQUEST)

    assert fake_cl.sent_messages[-1] == "Nothing was started."
    assert fake_cl.user_session.get("workflow_id") is None


@pytest.mark.asyncio
async def test_only_a_clear_approval_passes_the_gate() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl)
    await app.on_message(REQUEST)
    first = fake_cl.user_session.get("workflow_id")

    for unclear in ("I don't approve", "Looks good, build a login page next"):
        await app.on_message(SimpleNamespace(content=unclear))
        assert "Approval Needed" in fake_cl.sent_messages[-1]
    assert fake_cl.user_session.get("workflow_id") == first

    await app.on_message(SimpleNamespace(content="Reject, it has no tests"))
    assert "Rejected" in fake_cl.sent_messages[-1]


@pytest.mark.asyncio
async def test_request_during_a_running_workflow_starts_nothing() -> None:
    fake_cl: Any = _make_fake_chainlit()
    app = _app_with_service(fake_cl)
    running = app.get_workflow_service().start("First")
    fake_cl.user_session.set("workflow_id", str(running.workflow_id))

    await app.on_message(REQUEST)

    assert "still running" in fake_cl.sent_messages[-1]
    await app.get_workflow_service().shutdown()
