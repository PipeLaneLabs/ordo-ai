"""Which models OpenRouter offers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
import structlog

logger = structlog.get_logger()

_URL = "https://openrouter.ai/api/v1"
_TIMEOUT_SECONDS = 10
# Agents send whole files, so a small context would fail in the middle of a run.
_MIN_CONTEXT = 64_000


@dataclass(frozen=True)
class Model:
    """A text model with its price in USD per million tokens."""

    id: str
    name: str
    price_in: float
    price_out: float


async def fetch_models() -> list[Model]:
    """Return the usable text models by name, or none if OpenRouter is unreachable."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(f"{_URL}/models")
            response.raise_for_status()
            entries = response.json()["data"]
        models = [_read(entry) for entry in entries if _is_usable(entry)]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        logger.warning("model_list_unavailable", error=type(e).__name__)
        return []
    return sorted(models, key=lambda model: model.name.lower())


def _is_usable(entry: dict[str, Any]) -> bool:
    architecture, pricing = entry["architecture"], entry["pricing"]
    return (
        architecture["output_modalities"] == ["text"]
        # Batch models do not answer at once.
        and not str(entry["id"]).endswith(":batch")
        # A negative price means that a router picks the model, at an unknown price.
        and float(pricing["prompt"]) >= 0
        and (entry.get("context_length") or 0) >= _MIN_CONTEXT
    )


def _read(entry: dict[str, Any]) -> Model:
    pricing = entry["pricing"]
    return Model(
        id=str(entry["id"]),
        name=str(entry["name"]),
        price_in=float(pricing["prompt"]) * 1_000_000,
        price_out=float(pricing["completion"]) * 1_000_000,
    )
