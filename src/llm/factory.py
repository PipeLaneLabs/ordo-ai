"""Choose the LLM clients that the settings ask for."""

from __future__ import annotations

import structlog

from src.config import Settings
from src.exceptions import ConfigurationError, LLMProviderError
from src.llm.base_client import BaseLLMClient, LLMResponse
from src.llm.google_client import GoogleClient
from src.llm.openrouter_client import OpenRouterClient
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
    provider: str, settings: Settings, model: str | None, for_code: bool
) -> BaseLLMClient:
    if provider == "google":
        if settings.google_api_key is None:
            raise ConfigurationError("GOOGLE_API_KEY", "the main provider needs a key")
        code_model = settings.google_code_model if for_code else None
        return GoogleClient(settings, default_model=model or code_model)
    if settings.openrouter_api_key is None:
        raise ConfigurationError("OPENROUTER_API_KEY", "the main provider needs a key")
    return OpenRouterClient(settings, default_model=model)


def create_llm_client(
    settings: Settings, model: str | None = None, for_code: bool = False
) -> BaseLLMClient:
    """Build the primary client, with the fallback behind it if there is one.

    Args:
        settings: Names the providers and holds their keys.
        model: The primary provider's model to use in place of the one in the settings.
        for_code: On Google, use ``GOOGLE_CODE_MODEL``.
    """
    primary = _create(settings.primary_llm_provider, settings, model, for_code)
    second = settings.fallback_llm_provider
    if second == settings.primary_llm_provider:
        return primary
    keys = {
        "google": settings.google_api_key,
        "openrouter": settings.openrouter_api_key,
    }
    if keys[second] is None:
        return primary
    # The model name means nothing to the other provider.
    return FallbackClient(primary, _create(second, settings, None, for_code))
