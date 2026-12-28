"""Google AI Studio (Gemini) client, the default provider."""

from __future__ import annotations

from typing import ClassVar

from src.config import Settings
from src.llm.chat_client import ChatClient


class GoogleClient(ChatClient):
    """Google Gemini client. On Google's free tier the real charge is lower."""

    PROVIDER = "google"
    LABEL = "Google Gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
    # From the higher price that Google announced for 2027:
    # https://aistudio.google.com/docs/pricing
    PRICES: ClassVar[dict[str, tuple[float, float]]] = {
        "gemini-3.1-flash-lite": (0.25, 1.50),
        "gemini-3.5-flash-lite": (0.30, 2.50),
        "gemini-3.6-flash": (1.50, 7.50),
        "gemini-3.8-flash": (1.50, 7.50),
        "gemini-4-hydrogen": (1.50, 7.50),
        "gemini-4-neon": (3.00, 15.00),
        "gemini-4-carbon": (4.00, 20.00),
    }
    # Google asks to leave the temperature out for every later model.
    # https://aistudio.google.com/docs/whats-new-gemini-3.6
    WITH_TEMPERATURE: ClassVar[tuple[str, ...]] = ("gemini-2.", "gemini-3.1-", "gemma-")
    UNKNOWN_PRICE: ClassVar[tuple[float, float]] = (4.00, 20.00)

    def __init__(self, settings: Settings, default_model: str | None = None) -> None:
        """Use GOOGLE_API_KEY, and GOOGLE_MODEL if no model is named."""
        super().__init__(
            settings.google_api_key or "", default_model or settings.google_model
        )
