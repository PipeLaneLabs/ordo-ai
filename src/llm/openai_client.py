"""OpenAI client, for people who bring an OpenAI key."""

from __future__ import annotations

from typing import ClassVar

from src.config import Settings
from src.llm.chat_client import ChatClient


class OpenAIClient(ChatClient):
    """OpenAI client for the current GPT models."""

    PROVIDER = "openai"
    LABEL = "OpenAI"
    BASE_URL = "https://api.openai.com/v1"
    LIMIT_FIELD = "max_completion_tokens"
    # Standard prices for up to 272,000 prompt tokens, which no agent comes near:
    # https://developers.openai.com/api/docs/pricing
    PRICES: ClassVar[dict[str, tuple[float, float]]] = {
        "gpt-6-luna": (0.10, 0.50),
        "gpt-6.1-terra": (1.00, 5.00),
        "gpt-6.2-sol": (2.00, 10.00),
        "gpt-6.3-astra": (8.00, 40.00),
    }
    UNKNOWN_PRICE: ClassVar[tuple[float, float]] = (10.00, 50.00)

    def __init__(self, settings: Settings, default_model: str | None = None) -> None:
        """Use OPENAI_API_KEY, and OPENAI_MODEL if no model is named."""
        super().__init__(
            settings.openai_api_key or "", default_model or settings.openai_model
        )
