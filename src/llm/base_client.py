"""Base LLM client interface with retry logic and timeout handling.

This module provides an abstract base class for all LLM provider implementations.
Implements retry logic with exponential backoff and standardized error handling.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from http import HTTPStatus

import structlog
from pydantic import BaseModel, Field

from src.exceptions import LLMProviderError

logger = structlog.get_logger()

_LONGEST_DELAY = 60.0


class LLMResponse(BaseModel):
    """Standardized response from LLM providers."""

    content: str = Field(..., description="Generated text content")
    model: str = Field(..., description="Model used for generation")
    tokens_used: int = Field(..., description="Total tokens consumed")
    tokens_prompt: int = Field(0, description="Tokens in prompt")
    tokens_completion: int = Field(0, description="Tokens in completion")
    cost_usd: float = Field(0.0, description="Cost in USD")
    provider: str = Field(..., description="Provider name (openrouter/google)")
    finish_reason: str | None = Field(
        None, description="Reason for completion (stop/length/error)"
    )


class BaseLLMClient(ABC):
    """Abstract base class for LLM provider clients.

    All LLM providers (OpenRouter, Google) must implement this interface.
    Provides retry logic, timeout handling, and standardized error handling.

    Attributes:
        max_retries: How often a call is tried in all (default: 4)
        timeout_seconds: Request timeout in seconds (default: 300 = 5 minutes)
        retry_delay: Initial retry delay in seconds (default: 5)
        backoff_factor: Exponential backoff multiplier (default: 4)
        default_model: The model that answers when a call names none
    """

    default_model: str = "unknown"

    def __init__(
        self,
        max_retries: int = 4,
        timeout_seconds: int = 300,
        retry_delay: float = 5.0,
        backoff_factor: float = 4.0,
    ) -> None:
        """Initialize base LLM client.

        The waits are 5, 20 and 60 seconds: a busy model or a limit per minute needs
        more than a moment, and a failed call ends a run that was paid for.

        Args:
            max_retries: How often a call is tried in all
            timeout_seconds: Request timeout (5 minutes default per ARCHITECTURE.md)
            retry_delay: Initial delay between retries in seconds
            backoff_factor: Multiplier for exponential backoff
        """
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
        self.retry_delay = retry_delay
        self.backoff_factor = backoff_factor

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        max_tokens: int = 2000,
        temperature: float = 0.7,
        stop: list[str] | None = None,
        model: str | None = None,
        **_kwargs: object,
    ) -> LLMResponse:
        """Generate text from a prompt.

        Args:
            prompt: Input text prompt
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature (0.0 = deterministic, 1.0 = creative)
            stop: Stop sequences to end generation
            model: Model to use (default: the client's own)
            **_kwargs: Provider-specific parameters

        Returns:
            LLMResponse with generated content and metadata

        Raises:
            LLMProviderError: On provider API failures
            BudgetExhaustedError: If token/cost limits exceeded
        """

    @abstractmethod
    def calculate_cost(self, tokens_prompt: int, tokens_completion: int) -> float:
        """Calculate cost in USD for token usage.

        Args:
            tokens_prompt: Input prompt tokens
            tokens_completion: Generated completion tokens

        Returns:
            Cost in USD (0.0 for free models)
        """

    async def _retry_with_backoff(
        self, operation: Callable[[], Awaitable[LLMResponse]], operation_name: str
    ) -> LLMResponse:
        """Call the provider, and try again later when the fault may pass.

        Args:
            operation: Makes the call once.
            operation_name: Names the call in the error.

        Raises:
            LLMProviderError: At once if the provider refuses the request itself, or
                else after ``max_retries`` tries.
        """
        delay = self.retry_delay
        last_error: Exception | None = None
        reason = ""
        for attempt in range(1, self.max_retries + 1):
            try:
                return await asyncio.wait_for(operation(), self.timeout_seconds)
            except Exception as e:
                if _is_final(e):
                    raise
                last_error = e
                # A timeout has no text of its own.
                reason = str(e) or type(e).__name__
                logger.warning(
                    "llm_call_failed",
                    operation=operation_name,
                    error=reason,
                    attempt=attempt,
                    max_retries=self.max_retries,
                )
            if attempt < self.max_retries:
                await asyncio.sleep(delay)
                delay = min(delay * self.backoff_factor, _LONGEST_DELAY)
        details = last_error.details if isinstance(last_error, LLMProviderError) else {}
        raise LLMProviderError(
            message=f"{operation_name} failed after {self.max_retries} tries: {reason}",
            provider=self.__class__.__name__,
            # With the status code, which says why to the person who waits.
            details={**details, "last_error": reason, "attempts": self.max_retries},
        ) from last_error


def is_refusal(status: int) -> bool:
    """Return whether an HTTP status blames the request, and not the moment."""
    return (
        HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR
        and status not in (HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.REQUEST_TIMEOUT)
    )


def _is_final(error: Exception) -> bool:
    """Return whether the same request would fail again, as with a wrong key."""
    if not isinstance(error, LLMProviderError):
        return False
    status = error.details.get("status_code")
    return isinstance(status, int) and is_refusal(status)
