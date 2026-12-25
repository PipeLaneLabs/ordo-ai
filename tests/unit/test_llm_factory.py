"""Provider choice and fallback follow the settings."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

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


def make_client() -> tuple[FallbackClient, AsyncMock, AsyncMock]:
    client = create_llm_client(make_settings())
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

    primary.side_effect = LLMProviderError("down", "openrouter")
    assert await client.generate("hello", model="primary-model") is REPLY
    # The primary's model name means nothing to the other provider.
    assert "primary-model" not in fallback.call_args.args


async def test_other_errors_are_not_hidden_by_the_fallback() -> None:
    client, primary, fallback = make_client()
    primary.side_effect = TypeError("bug")

    with pytest.raises(TypeError):
        await client.generate("hello")
    fallback.assert_not_called()
