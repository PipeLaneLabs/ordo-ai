"""OpenRouter client, for the models of many makers with one key."""

from __future__ import annotations

from typing import Any, ClassVar

from src.config import Settings
from src.llm.chat_client import ChatClient


class OpenRouterClient(ChatClient):
    """OpenRouter client, which works with any of its text models."""

    PROVIDER = "openrouter"
    LABEL = "OpenRouter"
    BASE_URL = "https://openrouter.ai/api/v1"
    # Every reply says what it cost, so these count only if one does not.
    PRICES: ClassVar[dict[str, tuple[float, float]]] = {
        "deepseek/deepseek-v3.2": (0.27, 1.10),
    }
    UNKNOWN_PRICE: ClassVar[tuple[float, float]] = (10.00, 50.00)
    # OpenRouter leaves out what a model does not accept.
    WITH_TEMPERATURE: ClassVar[tuple[str, ...]] = ("",)

    def __init__(self, settings: Settings, default_model: str | None = None) -> None:
        """Use OPENROUTER_API_KEY, and OPENROUTER_MODEL if no model is named."""
        super().__init__(
            settings.openrouter_api_key or "",
            default_model or settings.openrouter_model,
        )

    def _cost(self, usage: dict[str, Any], model: str) -> float:
        """Return what OpenRouter charged, which is right for every model."""
        charged = usage.get("cost")
        return super()._cost(usage, model) if charged is None else float(charged)
