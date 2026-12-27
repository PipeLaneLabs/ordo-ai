"""Provider choice and fallback follow the settings."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from src.exceptions import LLMProviderError
from src.llm.base_client import LLMResponse
from src.llm.factory import FallbackClient, create_llm_client
from src.llm.google_client import GoogleClient
from src.llm.openrouter_client import OpenRouterClient
from tests.mocks.scripted_agents import make_settings

REPLY = LLMResponse(
    content="hi",
    model="m",
    tokens_used=1,
    tokens_prompt=1,
    tokens_completion=0,
    cost_usd=0.0,
    latency_ms=1,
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
    monkeypatch.setenv("POSTGRES_PASSWORD", secret)
    with pytest.raises(ValidationError, match="GOOGLE_API_KEY is missing") as error:
        make_settings(google_api_key="")
    assert secret not in str(error.value)
    with pytest.raises(ValidationError, match="OPENROUTER_API_KEY is missing"):
        make_settings(openrouter_api_key="", primary_llm_provider="openrouter")
    assert make_settings(openrouter_api_key="").openrouter_api_key is None


def test_a_chosen_model_is_for_the_primary_provider_only() -> None:
    client = create_llm_client(
        make_settings(fallback_llm_provider="openrouter"), model="gemini-chosen"
    )
    assert isinstance(client, FallbackClient)
    assert client.primary.default_model == "gemini-chosen"  # type: ignore[attr-defined]
    assert "gemini" not in client.fallback.default_model  # type: ignore[attr-defined]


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
