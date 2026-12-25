"""Choose the LLM clients that the settings ask for."""

from __future__ import annotations

import structlog

from src.config import Settings
from src.exceptions import LLMProviderError
from src.llm.base_client import BaseLLMClient, LLMResponse
from src.llm.google_client import GoogleClient
from src.llm.openrouter_client import OpenRouterClient
from src.observability.metrics import llm_fallback_triggered_total


logger = structlog.get_logger()

_CLIENTS = {"openrouter": OpenRouterClient, "google": GoogleClient}


class FallbackClient(BaseLLMClient):
    """Use a second provider when the first one fails after its own retries."""

    def __init__(self, primary: BaseLLMClient, fallback: BaseLLMClient) -> None:
        super().__init__()
        self.primary = primary
        self.fallback = fallback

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


def create_llm_client(settings: Settings) -> BaseLLMClient:
    """Build the primary client, with the fallback behind it if it differs."""
    primary = _CLIENTS[settings.primary_llm_provider](settings)
    if settings.fallback_llm_provider == settings.primary_llm_provider:
        return primary
    return FallbackClient(primary, _CLIENTS[settings.fallback_llm_provider](settings))
