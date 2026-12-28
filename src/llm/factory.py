"""Choose the LLM clients that the settings ask for."""

from __future__ import annotations

import structlog

from src.config import Settings
from src.exceptions import ConfigurationError, LLMProviderError
from src.llm import catalog
from src.llm.base_client import BaseLLMClient, LLMResponse
from src.observability.metrics import llm_fallback_triggered_total

logger = structlog.get_logger()


class FallbackClient(BaseLLMClient):
    """Use a second provider when the first one fails after its own retries."""

    def __init__(self, primary: BaseLLMClient, fallback: BaseLLMClient) -> None:
        super().__init__()
        self.primary = primary
        self.fallback = fallback
        self.default_model = primary.default_model

    async def generate(
        self,
        prompt: str,
        max_tokens: int = 2000,
        temperature: float = 0.7,
        stop: list[str] | None = None,
        model: str | None = None,
        **kwargs: object,
    ) -> LLMResponse:
        """Generate with the primary provider, or the fallback if it fails.

        ``model`` applies to the primary only; the fallback uses its own default,
        because model names differ between providers.

        Raises:
            LLMProviderError: If both providers fail.
        """
        try:
            return await self.primary.generate(
                prompt, max_tokens, temperature, stop, model, **kwargs
            )
        except LLMProviderError as e:
            logger.warning("llm_fallback", error=str(e))
            llm_fallback_triggered_total.labels(
                primary_provider=type(self.primary).__name__,
                fallback_provider=type(self.fallback).__name__,
            ).inc()
            return await self.fallback.generate(prompt, max_tokens, temperature, stop)

    def count_tokens(self, text: str) -> int:
        """Count tokens as the primary provider does."""
        return self.primary.count_tokens(text)

    def calculate_cost(self, tokens_prompt: int, tokens_completion: int) -> float:
        """Calculate cost at the primary provider's prices."""
        return self.primary.calculate_cost(tokens_prompt, tokens_completion)


def _create(
    provider: str, settings: Settings, model: str | None, *, for_code: bool
) -> BaseLLMClient:
    if not catalog.has_key(settings, provider):
        raise ConfigurationError(f"{provider.upper()}_API_KEY", "the model needs a key")
    model = model or catalog.default_model(settings, provider, for_code=for_code)
    return catalog.PROVIDERS[provider].client(settings, model)


def create_llm_client(
    settings: Settings, model: str | None = None, *, for_code: bool = False
) -> BaseLLMClient:
    """Build the client for a model, with the fallback behind it if there is one.

    Args:
        settings: Names the providers and holds their keys.
        model: A choice such as ``openai:gpt-6-luna``. A name without a provider
            belongs to the primary one (default: the model in the settings).
        for_code: Use the default for the agents that write or judge code.
    """
    main, second = settings.primary_llm_provider, settings.fallback_llm_provider
    provider, name = catalog.split(settings, model) if model else (main, None)
    client = _create(provider, settings, name, for_code=for_code)
    # A person who chose another provider did not ask for the fallback of this one.
    if second in (None, provider) or provider != main:
        return client
    if not catalog.has_key(settings, second):
        return client
    # The model name means nothing to the other provider.
    return FallbackClient(client, _create(second, settings, None, for_code=for_code))
