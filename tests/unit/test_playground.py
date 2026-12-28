"""Whose key pays, which model runs, and what it cost."""

from __future__ import annotations

import importlib
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from src.exceptions import ConfigurationError
from src.llm import openrouter_account
from src.llm.factory import FallbackClient, create_llm_client
from src.llm.google_client import GoogleClient
from src.llm.openrouter_client import OpenRouterClient
from src.orchestration.factory import build_controller
from tests.mocks.scripted_agents import make_settings

# Taken before conftest replaces it for every test.
FETCH_MODELS = openrouter_account.fetch_models
HTTPX_CLIENT = httpx.AsyncClient


def answer(monkeypatch: pytest.MonkeyPatch, status: int, body: Any) -> list[Any]:
    """Make every HTTP call return this, and collect the requests."""
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **_kw: HTTPX_CLIENT(transport=httpx.MockTransport(handle)),
    )
    return seen


def reply(**usage: Any) -> dict[str, Any]:
    return {"choices": [{"message": {"content": "hi"}}], "usage": usage}


def entry(model_id: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": model_id,
        "name": model_id.upper(),
        "context_length": 128_000,
        "architecture": {"output_modalities": ["text"]},
        "pricing": {"prompt": "0.00000026", "completion": "0.00000038"},
        **changes,
    }


@pytest.fixture
def agents(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Collect the agents that a new controller is given."""
    given: dict[str, Any] = {}
    monkeypatch.setattr(
        "src.orchestration.factory.OrchestrationController",
        lambda _settings, agents, **_options: given.update(agents),
    )
    return given


async def test_cost_is_what_openrouter_charged(monkeypatch: pytest.MonkeyPatch) -> None:
    answer(monkeypatch, 200, reply(prompt_tokens=10, completion_tokens=5, cost=0.0123))
    client = OpenRouterClient(make_settings(), default_model="new/model")

    assert (await client.generate("hello")).cost_usd == 0.0123


async def test_model_comes_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = answer(monkeypatch, 200, reply(cost=0))
    settings = make_settings(openrouter_model="some/model")

    assert (await OpenRouterClient(settings).generate("hello")).model == "some/model"
    assert b"some/model" in seen[0].content


def test_no_key_for_the_fallback_means_no_fallback() -> None:
    providers = {"primary_llm_provider": "openrouter"}
    assert isinstance(create_llm_client(make_settings(**providers)), OpenRouterClient)
    providers["fallback_llm_provider"] = "google"
    both = make_settings(**providers)
    assert isinstance(create_llm_client(both), FallbackClient)
    without = make_settings(**providers, google_api_key="")
    assert isinstance(create_llm_client(without), OpenRouterClient)
    # A playground starts without the owner's keys, but the REST API needs one.
    for provider in ("google", "openrouter"):
        playground = make_settings(
            playground_mode=True,
            primary_llm_provider=provider,
            google_api_key="",
            openrouter_api_key="",
        )
        with pytest.raises(ConfigurationError):
            create_llm_client(playground)


def test_only_the_coding_agents_use_the_code_model(
    tmp_path: Any, agents: dict[str, Any]
) -> None:
    settings = make_settings(workspace_dir=str(tmp_path))
    main, code = OpenRouterClient(settings), OpenRouterClient(settings)

    build_controller(settings, "w", llm_client=main, code_llm_client=code)

    used = {node for node, agent in agents.items() if agent.llm_client is code}
    assert used == {
        "tier_0_deviation",
        "tier_1_validator",
        "tier_3_engineer",
        "tier_3_quality",
        "tier_4_product",
        "tier_5_docs",
    }


async def test_model_list_leaves_out_what_cannot_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free = {"prompt": "0", "completion": "0"}
    answer(
        monkeypatch,
        200,
        {
            "data": [
                entry("b/paid"),
                entry("a/free", pricing=free),
                entry("a/slow:batch"),
                entry("a/router", pricing={"prompt": "-1", "completion": "-1"}),
                entry("a/small", context_length=8_000),
                entry("a/image", architecture={"output_modalities": ["image"]}),
            ]
        },
    )

    models = await FETCH_MODELS()

    assert [model.id for model in models] == ["a/free", "b/paid"]
    assert models[0].label == "A/FREE (free)"
    assert models[1].label == "B/PAID ($0.26 / $0.38)"


async def test_model_list_survives_a_bad_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for status, body in ((500, {}), (200, {}), (200, {"data": [{"id": "x"}]})):
        answer(monkeypatch, status, body)
        assert await FETCH_MODELS() == []


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"data": {"limit_remaining": None}}, None),
        (200, {"data": {"limit_remaining": 1.5}}, None),
        (200, {"data": {"limit_remaining": 0}}, "spending limit"),
        (200, {}, "could not be read"),
        (401, {}, "does not accept"),
        (500, {}, "HTTP 500"),
    ],
)
async def test_key_check(
    monkeypatch: pytest.MonkeyPatch, status: int, body: Any, expected: str | None
) -> None:
    answer(monkeypatch, status, body)
    problem = await openrouter_account.key_problem("sk-or-users-key")

    if expected is None:
        assert problem is None
    else:
        assert problem is not None
        assert expected in problem
        assert "users-key" not in problem


@pytest.mark.parametrize("key", ["", "  ", "clé", "a\nb"])
async def test_a_malformed_key_is_not_sent(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    seen = answer(monkeypatch, 200, {"data": {}})
    assert await openrouter_account.key_problem(key)
    assert seen == []


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> Any:
    """Load the chat's model choices with a user who brought a key."""
    importlib.import_module("tests.unit.test_chainlit_app")  # Installs the stand-in
    models = importlib.import_module("src.chainlit_app.models")
    session = {
        "env": {"OPENROUTER_API_KEY": "sk-or-users-key"},
        "chat_settings": {"model": "their/model", "code_model": "their/coder"},
    }
    monkeypatch.setattr(models.cl, "user_session", session)
    monkeypatch.setattr(models.settings, "workspace_dir", str(tmp_path))
    # The developer's own .env may have it on.
    monkeypatch.setattr(models.settings, "playground_mode", False)
    monkeypatch.setattr(models.settings, "primary_llm_provider", "google")
    monkeypatch.setattr(models.settings, "fallback_llm_provider", "google")
    return models


def test_playground_never_uses_the_owners_keys(
    chat: Any, agents: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat.settings, "playground_mode", True)

    chat.controller_factory()("w")

    assert len(agents) > 10
    for agent in agents.values():
        assert type(agent.llm_client) is OpenRouterClient
        assert agent.llm_client.api_key == "sk-or-users-key"
        assert agent.budget_guard is not chat.shared_budget_guard()
    assert agents["tier_1_architect"].llm_client.default_model == "their/model"
    assert agents["tier_3_engineer"].llm_client.default_model == "their/coder"


async def test_playground_needs_a_key(
    chat: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    chat.cl.user_session["env"] = {}
    assert await chat.key_problem() is None

    monkeypatch.setattr(chat.settings, "playground_mode", True)
    assert await chat.key_problem()


def test_outside_the_playground_the_owner_pays(
    chat: Any, agents: dict[str, Any]
) -> None:
    chat.controller_factory()("w")

    client = agents["tier_1_architect"].llm_client
    assert type(client) is GoogleClient
    assert client.api_key == chat.settings.google_api_key
    assert client.default_model == "their/model"
    assert agents["tier_3_engineer"].llm_client.default_model == "their/coder"
    guard = agents["tier_1_architect"].budget_guard
    assert guard is chat.shared_budget_guard()


async def test_the_chat_offers_the_models_of_the_provider_that_charges(
    chat: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def offered() -> Any:
        panel = MagicMock(return_value=MagicMock(send=AsyncMock()))
        monkeypatch.setattr(chat.cl, "ChatSettings", panel, raising=False)
        monkeypatch.setattr(chat, "Select", lambda **options: options)
        await chat.offer_models()
        return panel.call_args.args[0]

    main, code = await offered()
    assert chat.provider_name() == "Google Gemini"
    assert all(name.startswith("gemini-") for name in main["items"].values())
    assert main["initial_value"] == chat.settings.google_model
    assert code["initial_value"] == chat.settings.google_code_model
    chat.cl.user_session["chat_settings"] = None
    assert chat.chosen_models() == (main["initial_value"], code["initial_value"])

    monkeypatch.setattr(chat.settings, "playground_mode", True)
    assert chat.provider_name() == "OpenRouter"
    assert (await offered())[1]["initial_value"] == chat.settings.openrouter_model
