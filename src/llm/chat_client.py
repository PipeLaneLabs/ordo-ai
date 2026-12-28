"""The part that Google and OpenAI share: the chat address, and list prices."""

from __future__ import annotations

import time
from typing import ClassVar, cast

import httpx
import structlog

from src.exceptions import LLMProviderError
from src.llm.base_client import BaseLLMClient, LLMResponse

logger = structlog.get_logger()


class ChatClient(BaseLLMClient):
    """Client for an address in OpenAI's chat format, with the key as a bearer token.

    These providers do not report what a call cost, so the cost is the list price of
    the tokens used.

    Attributes:
        api_key: Key of the provider
        default_model: Model to use if a call names none
    """

    PROVIDER: ClassVar[str]
    LABEL: ClassVar[str]
    BASE_URL: ClassVar[str]
    LIMIT_FIELD: ClassVar[str] = "max_tokens"
    # USD per 1M tokens (prompt, completion). The app offers exactly these models.
    PRICES: ClassVar[dict[str, tuple[float, float]]]
    # For any other model, so that the budget limit never counts it as free.
    UNKNOWN_PRICE: ClassVar[tuple[float, float]]
    # How the names of the models start that still take a temperature.
    WITH_TEMPERATURE: ClassVar[tuple[str, ...]] = ()

    def __init__(self, api_key: str, default_model: str) -> None:
        """Keep the key and the model."""
        super().__init__()
        self.api_key = api_key
        self.default_model = default_model

    async def generate(
        self,
        prompt: str,
        max_tokens: int = 2000,
        temperature: float = 0.7,
        stop: list[str] | None = None,
        model: str | None = None,
        **_kwargs: object,
    ) -> LLMResponse:
        """Ask the model once, with retries.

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
                self.LIMIT_FIELD: max_tokens,
            }
            if model.startswith(self.WITH_TEMPERATURE):
                payload["temperature"] = temperature
            else:
                # Thinking counts towards the limit and can use up all of it.
                payload["reasoning_effort"] = "low"
            if stop:
                payload["stop"] = stop
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"{self.BASE_URL}/chat/completions",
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
                    message=f"{self.LABEL} API error: {e.response.text[:500]}",
                    provider=self.PROVIDER,
                    details={"status_code": e.response.status_code, "model": model},
                ) from e
            except httpx.RequestError as e:
                raise LLMProviderError(
                    message=f"{self.LABEL} request failed: {e!s}",
                    provider=self.PROVIDER,
                    details={"model": model, "error": str(e)},
                ) from e
            except (KeyError, IndexError, TypeError, ValueError) as e:
                raise LLMProviderError(
                    message=f"Unexpected {self.LABEL} response format: {e}",
                    provider=self.PROVIDER,
                    details={"model": model},
                ) from e

            # The total also counts thinking, which is billed as output.
            tokens_completion = tokens_total - tokens_prompt
            return LLMResponse(
                content=content,
                model=model,
                tokens_used=tokens_total,
                tokens_prompt=tokens_prompt,
                tokens_completion=tokens_completion,
                cost_usd=self.calculate_cost(tokens_prompt, tokens_completion, model),
                latency_ms=int((time.time() - started) * 1000),
                provider=self.PROVIDER,
                finish_reason=finish_reason,
            )

        return cast(
            LLMResponse,
            await self._retry_with_backoff(
                _call_api,
                f"{self.LABEL} generate ({model})",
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
