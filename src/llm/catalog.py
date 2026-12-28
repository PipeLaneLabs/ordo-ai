"""The model providers, and the models that each of them offers.

A provider is on offer when its key is in the settings. To add one, write its client,
add ``<id>_api_key`` and ``<id>_model`` to the settings, and add it to ``PROVIDERS``.

A choice of a model is a text such as ``google:gemini-3.8-flash``, because two
providers can offer a model with the same name.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from src.config import Settings
from src.llm import openrouter_account
from src.llm.base_client import BaseLLMClient
from src.llm.google_client import GoogleClient
from src.llm.openai_client import OpenAIClient
from src.llm.openrouter_client import OpenRouterClient

# OpenRouter's list changes a few times a week.
_LIST_SECONDS = 600


@dataclass(frozen=True)
class Offer:
    """A model that a person can choose, with its price in USD per million tokens."""

    id: str
    provider: str
    name: str
    price_in: float
    price_out: float


@dataclass(frozen=True)
class Provider:
    """Who runs a model and charges for it."""

    label: str
    client: Callable[[Settings, str | None], BaseLLMClient]
    # Empty if the provider publishes its own list, as OpenRouter does.
    prices: dict[str, tuple[float, float]]


# The first one with a key is the default.
PROVIDERS: dict[str, Provider] = {
    "google": Provider("Google Gemini", GoogleClient, GoogleClient.PRICES),
    "openai": Provider("OpenAI", OpenAIClient, OpenAIClient.PRICES),
    "openrouter": Provider("OpenRouter", OpenRouterClient, {}),
}

# The pairs in docs/results.md: for most agents, and for those that write code.
MEASURED = (
    ("google:gemini-3.1-flash-lite", "google:gemini-3.8-flash"),
    ("google:gemini-3.1-flash-lite", "google:gemini-3.1-flash-lite"),
)

_listed: tuple[float, list[openrouter_account.Model]] = (0.0, [])


def has_key(settings: Settings, provider: str) -> bool:
    """Return whether the settings hold the key of this provider."""
    return getattr(settings, f"{provider}_api_key") is not None


def default_model(settings: Settings, provider: str, *, for_code: bool) -> str:
    """Return the provider's model from the settings, without the provider."""
    model = getattr(settings, f"{provider}_model")
    return str(
        getattr(settings, f"{provider}_code_model", model) if for_code else model
    )


def default_choices(settings: Settings, provider: str | None = None) -> tuple[str, str]:
    """Return the choice for most agents, and the one for those that write code."""
    provider = provider or settings.primary_llm_provider
    plan, code = (
        f"{provider}:{default_model(settings, provider, for_code=for_code)}"
        for for_code in (False, True)
    )
    return plan, code


def split(settings: Settings, choice: str) -> tuple[str, str]:
    """Return the provider and the model of a choice.

    Runs from before there were several providers name only the model.
    """
    provider, _, model = choice.partition(":")
    if provider in PROVIDERS and model:
        return provider, model
    return settings.primary_llm_provider, choice


def model_name(choice: str) -> str:
    """Return a choice as people know it, without the provider."""
    provider, _, model = choice.partition(":")
    return model if provider in PROVIDERS and model else choice


async def offers(settings: Settings) -> list[Offer]:
    """Return every model that the keys in the settings can pay for."""
    found: list[Offer] = []
    for name, provider in PROVIDERS.items():
        if not has_key(settings, name):
            continue
        prices = provider.prices or {
            model.id: (model.price_in, model.price_out)
            for model in await _openrouter_models()
        }
        found += [
            Offer(f"{name}:{model}", name, model, price_in, price_out)
            for model, (price_in, price_out) in prices.items()
        ]
    return found


async def _openrouter_models() -> list[openrouter_account.Model]:
    global _listed
    at, models = _listed
    if not models or time.monotonic() - at > _LIST_SECONDS:
        # Without an answer, the old list is better than none.
        models = await openrouter_account.fetch_models() or models
        _listed = time.monotonic(), models
    return models
