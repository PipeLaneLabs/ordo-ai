"""Google AI Studio (Gemini) client, for use as the main or the fallback provider.

It calls Google's OpenAI-compatible address, so the key travels as a bearer token.
"""

from __future__ import annotations

import time
from typing import ClassVar, cast

import httpx
import structlog

from src.config import Settings
from src.exceptions import LLMProviderError
from src.llm.base_client import BaseLLMClient, LLMResponse

logger = structlog.get_logger()


class GoogleClient(BaseLLMClient):
    """Google Gemini client.

    Google does not report what a call cost, so the cost is the list price of the
    tokens used. On Google's free tier the real charge is lower.

    Attributes:
        api_key: Google AI Studio API key
        base_url: Google's OpenAI-compatible endpoint
        default_model: Model to use if a call names none
    """

    # USD per 1M tokens (prompt, completion), from the higher price that Google
    # announced for 2027: https://aistudio.google.com/docs/pricing
    PRICES: ClassVar[dict[str, tuple[float, float]]] = {
        "gemini-3.1-flash-lite": (0.25, 1.50),
        "gemini-3.5-flash-lite": (0.30, 2.50),
        "gemini-3.6-flash": (1.50, 7.50),
        "gemini-3.8-flash": (1.50, 7.50),
    }
    # Google asks to leave the temperature out for every later model.
    # https://aistudio.google.com/docs/whats-new-gemini-3.6
    WITH_TEMPERATURE: ClassVar[tuple[str, ...]] = ("gemini-2.", "gemini-3.1-", "gemma-")
    # For any other model, so that the budget limit never counts it as free.
    UNKNOWN_PRICE: ClassVar[tuple[float, float]] = (4.00, 20.00)

    def __init__(
        self,
        settings: Settings,
        default_model: str | None = None,
        **_kwargs: object,
    ) -> None:
        """Initialize the client.

        Args:
            settings: Application settings with GOOGLE_API_KEY
            default_model: Model to use (default: GOOGLE_MODEL)
            **_kwargs: Ignored
        """
        super().__init__()
        self.api_key = settings.google_api_key or ""
        self.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        self.default_model = default_model or settings.google_model

    async def generate(
        self,
        prompt: str,
        max_tokens: int = 2000,
        temperature: float = 0.7,
        stop: list[str] | None = None,
        model: str | None = None,
        **_kwargs: object,
    ) -> LLMResponse:
        """Generate text using the Gemini API.

        Args:
            prompt: Input text prompt
            max_tokens: Maximum tokens to generate, including the model's thinking
            temperature: Sampling temperature (0.0-1.0)
            stop: Stop sequences
            model: Model name (uses default_model if None)
            **_kwargs: Ignored

        Returns:
            LLMResponse with generated content and metadata

        Raises:
            LLMProviderError: On API failures
        """
        model = model or self.default_model

        async def _call_api() -> LLMResponse:
            started = time.time()
            payload: dict[str, object] = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
            }
            if model.startswith(self.WITH_TEMPERATURE):
                payload["temperature"] = temperature
            else:
                # Thinking counts towards max_tokens and can use up all of it.
                payload["reasoning_effort"] = "low"
            if stop:
                payload["stop"] = stop
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        # A header, not "?key=": httpx logs every request URL.
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        timeout=self.timeout_seconds,
                    )
                response.raise_for_status()
                data = response.json()
                choice = data["choices"][0]
                content = choice["message"].get("content") or ""
                finish_reason = choice.get("finish_reason")
                if not content and finish_reason != "length":
                    raise KeyError(f"no text (finish reason: {finish_reason})")
                usage = data["usage"]
                tokens_prompt = usage["prompt_tokens"]
                tokens_total = usage["total_tokens"]
            except httpx.HTTPStatusError as e:
                raise LLMProviderError(
                    message=f"Google Gemini API error: {e.response.text[:500]}",
                    provider="google",
                    details={"status_code": e.response.status_code, "model": model},
                ) from e
            except httpx.RequestError as e:
                raise LLMProviderError(
                    message=f"Google Gemini request failed: {e!s}",
                    provider="google",
                    details={"model": model, "error": str(e)},
                ) from e
            except (KeyError, IndexError, TypeError, ValueError) as e:
                raise LLMProviderError(
                    message=f"Unexpected Google Gemini response format: {e}",
                    provider="google",
                    details={"model": model},
                ) from e

            # The total also counts thinking, which Google bills as output.
            tokens_completion = tokens_total - tokens_prompt
            return LLMResponse(
                content=content,
                model=model,
                tokens_used=tokens_total,
                tokens_prompt=tokens_prompt,
                tokens_completion=tokens_completion,
                cost_usd=self.calculate_cost(tokens_prompt, tokens_completion, model),
                latency_ms=int((time.time() - started) * 1000),
                provider="google",
                finish_reason=finish_reason,
            )

        return cast(
            LLMResponse,
            await self._retry_with_backoff(
                _call_api,
                f"Google Gemini generate ({model})",
            ),
        )

    def count_tokens(self, text: str) -> int:
        """Estimate tokens at four characters each."""
        return len(text) // 4

    def calculate_cost(
        self, tokens_prompt: int, tokens_completion: int, model: str | None = None
    ) -> float:
        """Return the list price of these tokens in USD."""
        model = model or self.default_model
        if model not in self.PRICES:
            logger.warning("model_price_unknown", model=model)
        price_in, price_out = self.PRICES.get(model, self.UNKNOWN_PRICE)
        return round(
            (tokens_prompt * price_in + tokens_completion * price_out) / 1_000_000, 6
        )
