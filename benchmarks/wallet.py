"""A limit on what a whole benchmark can cost, checked before each model call."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from src.exceptions import BudgetExhaustedError, LLMProviderError
from src.llm.base_client import BaseLLMClient, LLMResponse

# English and code need about four characters for a token; this allows for more tokens.
_CHARACTERS_PER_TOKEN = 2
# Seconds before the next attempt. The runs work side by side, so Google may ask to wait.
_WAITS = (5, 20, 60, None)


class Wallet:
    """Money that all runs share. A call sets its highest possible price aside first."""

    def __init__(
        self,
        limit_usd: float,
        spent_usd: float = 0.0,
        saved: Callable[[float], None] = lambda _: None,
    ) -> None:
        """Start with what was already spent.

        Args:
            limit_usd: The runs together never cost more than this.
            spent_usd: What earlier runs under the same limit cost.
            saved: Called with the new sum after every change, so that it survives.
        """
        self.limit_usd = limit_usd
        self.spent_usd = spent_usd
        self._saved = saved

    def pay(self, usd: float) -> None:
        """Take out money, or put back what was not needed if it is below zero.

        Raises:
            BudgetExhaustedError: If there is not enough left.
        """
        if self.spent_usd + usd > self.limit_usd:
            raise BudgetExhaustedError(
                limit=self.limit_usd, used=self.spent_usd, budget_type="benchmark USD"
            )
        self.spent_usd += usd
        self._saved(self.spent_usd)


class MeteredClient(BaseLLMClient):
    """Pay for each attempt from the wallet, retries included."""

    def __init__(self, client: BaseLLMClient, wallet: Wallet) -> None:
        """Take over the retries, because each one may cost money."""
        super().__init__()
        self._client = client
        self._wallet = wallet
        self.default_model = client.default_model
        client.max_retries = 1

    async def generate(
        self,
        prompt: str,
        max_tokens: int = 2000,
        temperature: float = 0.7,
        stop: list[str] | None = None,
        model: str | None = None,
        **kwargs: object,
    ) -> LLMResponse:
        """Generate, with the highest possible price set aside before each attempt."""
        highest = self._client.calculate_cost(
            len(prompt.encode()) // _CHARACTERS_PER_TOKEN, max_tokens
        )
        for wait in _WAITS:
            self._wallet.pay(highest)
            try:
                response = await self._client.generate(
                    prompt, max_tokens, temperature, stop, model, **kwargs
                )
            except LLMProviderError as e:
                error = e.__cause__ if isinstance(e.__cause__, LLMProviderError) else e
                status = error.details.get("status_code")
                # A refused call is free. Any other failure may have been charged.
                if status is not None:
                    self._wallet.pay(-highest)
                refused_for_good = status is not None and 400 <= status < 429
                if wait is None or refused_for_good:
                    raise error from e
                await asyncio.sleep(wait)
                continue
            self._wallet.pay(response.cost_usd - highest)
            return response
        raise AssertionError("the last attempt returns or raises")

    def count_tokens(self, text: str) -> int:
        """Count as the model's own client does."""
        return self._client.count_tokens(text)

    def calculate_cost(self, tokens_prompt: int, tokens_completion: int) -> float:
        """Price tokens as the model's own client does."""
        return self._client.calculate_cost(tokens_prompt, tokens_completion)
