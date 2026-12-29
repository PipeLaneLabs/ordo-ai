"""Provider choice and fallback follow the settings."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from src.exceptions import ConfigurationError, LLMProviderError
from src.llm import catalog
from src.llm.base_client import LLMResponse
from src.llm.factory import FallbackClient, create_llm_client
from src.llm.google_client import GoogleClient
from src.llm.openai_client import OpenAIClient
from src.llm.openrouter_account import Model
from src.llm.openrouter_client import OpenRouterClient
from src.orchestration.factory import build_controller
from tests.mocks.scripted_agents import make_settings

REPLY = LLMResponse(
    content="hi",
    model="m",
    tokens_used=1,
    tokens_prompt=1,
    tokens_completion=0,
    cost_usd=0.0,
    provider="p",
    finish_reason="stop",
)


def test_google_is_the_only_provider_unless_the_settings_say_otherwise() -> None:
    # The tests set both keys, so an OpenRouter key alone does not bring it in.
    main = create_llm_client(make_settings())
    code = create_llm_client(make_settings(), for_code=True)

    assert isinstance(main, GoogleClient)
    assert isinstance(code, GoogleClient)
    assert main.default_model == "gemini-3.1-flash-lite"
    assert code.default_model == "gemini-3.8-flash"


def test_the_app_does_not_start_without_the_key_that_pays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "do-not-show-this-password"
    monkeypatch.setenv("PULL_REQUEST_TOKEN", secret)
    with pytest.raises(ValidationError, match="GOOGLE_API_KEY is missing") as error:
        make_settings(google_api_key="", primary_llm_provider="google")
    assert secret not in str(error.value)
    with pytest.raises(ValidationError, match="OPENROUTER_API_KEY is missing"):
        make_settings(openrouter_api_key="", primary_llm_provider="openrouter")
    with pytest.raises(ValidationError, match="No model key is set"):
        make_settings(google_api_key="", openrouter_api_key="")
    assert make_settings(openrouter_api_key="").openrouter_api_key is None


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        ({"openai_api_key": "test-openai-key"}, "google"),
        ({"google_api_key": "", "openai_api_key": "test-openai-key"}, "openai"),
        ({"google_api_key": ""}, "openrouter"),
    ],
)
def test_the_first_provider_with_a_key_is_the_default(
    keys: dict[str, str], expected: str
) -> None:
    # An empty line in .env must not count as a choice.
    assert make_settings(primary_llm_provider="", **keys).primary_llm_provider == (
        expected
    )


def test_a_choice_names_its_provider() -> None:
    settings = make_settings(
        openai_api_key="test-openai-key", fallback_llm_provider="openrouter"
    )

    client = create_llm_client(settings, model="openai:gpt-6-luna")
    assert isinstance(client, OpenAIClient), "no fallback for a provider of one's own"
    assert client.default_model == "gpt-6-luna"

    # The colon at the end belongs to the model's name.
    free = create_llm_client(settings, model="openrouter:some/model:free")
    assert isinstance(free, OpenRouterClient)
    assert free.default_model == "some/model:free"

    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_llm_client(make_settings(), model="openai:gpt-6-luna")


async def test_only_providers_with_a_key_are_on_offer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listed = AsyncMock(return_value=[Model("a/b", "B", 0.1, 0.2)])
    monkeypatch.setattr("src.llm.openrouter_account.fetch_models", listed)
    monkeypatch.setattr(catalog, "_openrouter", catalog._OpenRouterList())

    only_google = await catalog.offers(make_settings(openrouter_api_key=""))
    assert {offer.provider for offer in only_google} == {"google"}
    listed.assert_not_called()

    settings = make_settings(google_api_key="", openai_api_key="test-openai-key")
    offers = await catalog.offers(settings)
    assert {offer.provider for offer in offers} == {"openai", "openrouter"}
    assert offers[-1] == catalog.Offer("openrouter:a/b", "openrouter", "a/b", 0.1, 0.2)
    await catalog.offers(settings)
    listed.assert_awaited_once()


@pytest.mark.parametrize("provider", ["google", "openai"])
@pytest.mark.parametrize("for_code", [False, True])
def test_the_defaults_have_a_known_price(provider: str, for_code: bool) -> None:
    model = catalog.default_model(make_settings(), provider, for_code=for_code)
    assert model in catalog.PROVIDERS[provider].prices


def test_a_chosen_model_is_for_the_primary_provider_only() -> None:
    client = create_llm_client(
        make_settings(fallback_llm_provider="openrouter"), model="gemini-chosen"
    )
    assert isinstance(client, FallbackClient)
    assert client.primary.default_model == client.default_model == "gemini-chosen"
    assert "gemini" not in client.fallback.default_model


def make_client() -> tuple[FallbackClient, AsyncMock, AsyncMock]:
    client = create_llm_client(make_settings(fallback_llm_provider="openrouter"))
    assert isinstance(client, FallbackClient)
    primary, fallback = AsyncMock(return_value=REPLY), AsyncMock(return_value=REPLY)
    client.primary.generate = primary  # type: ignore[method-assign]
    client.fallback.generate = fallback  # type: ignore[method-assign]
    return client, primary, fallback


def test_settings_choose_the_providers() -> None:
    client = create_llm_client(
        make_settings(primary_llm_provider="google", fallback_llm_provider="openrouter")
    )
    assert isinstance(client, FallbackClient)
    assert isinstance(client.primary, GoogleClient)
    assert isinstance(client.fallback, OpenRouterClient)


def test_same_provider_twice_means_no_fallback() -> None:
    client = create_llm_client(
        make_settings(primary_llm_provider="google", fallback_llm_provider="google")
    )
    assert isinstance(client, GoogleClient)


async def test_fallback_is_used_only_when_the_primary_fails() -> None:
    client, primary, fallback = make_client()

    assert await client.generate("hello", model="primary-model") is REPLY
    fallback.assert_not_called()

    primary.side_effect = LLMProviderError("down", "google")
    assert await client.generate("hello", model="primary-model") is REPLY
    # The primary's model name means nothing to the other provider.
    assert "primary-model" not in fallback.call_args.args


async def test_other_errors_are_not_hidden_by_the_fallback() -> None:
    client, primary, fallback = make_client()
    primary.side_effect = TypeError("bug")

    with pytest.raises(TypeError):
        await client.generate("hello")
    fallback.assert_not_called()


def test_only_the_agents_that_write_or_judge_code_use_the_code_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: dict[str, Any] = {}
    monkeypatch.setattr(
        "src.orchestration.factory.OrchestrationController",
        lambda _settings, agents, **_options: given.update(agents),
    )
    settings = make_settings(workspace_dir=str(tmp_path))
    main, code = OpenRouterClient(settings), OpenRouterClient(settings)

    build_controller(settings, "w", llm_client=main, code_llm_client=code)

    assert {node for node, agent in given.items() if agent.llm_client is code} == {
        "tier_0_deviation",
        "tier_1_validator",
        "tier_3_engineer",
        "tier_3_quality",
        "tier_4_product",
        "tier_5_docs",
    }


def test_a_fallback_without_a_key_is_no_fallback() -> None:
    client = create_llm_client(
        make_settings(
            primary_llm_provider="openrouter",
            fallback_llm_provider="google",
            google_api_key="",
        )
    )
    assert isinstance(client, OpenRouterClient)
