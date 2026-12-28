"""The errors of the workflow, all of them ``WorkflowError``."""

from typing import Any


class WorkflowError(Exception):
    """Base exception for all workflow-related errors."""

    # State with the cost of the failed call included, if an LLM call was made.
    charged_state: Any = None


class BudgetExhaustedError(WorkflowError):
    """Raised when token or cost budget is exhausted."""

    def __init__(
        self,
        limit: float,
        requested: float = 0.0,
        used: float | None = None,
        budget_type: str = "tokens",
    ) -> None:
        self.budget_type = budget_type
        self.limit = limit
        self.requested = requested
        self.used = used if used is not None else requested
        super().__init__(
            f"Budget exhausted: {self.used:,.0f} {budget_type} used / "
            f"{limit:,.0f} limit"
        )


class AgentRejectionError(WorkflowError):
    """Raised when an agent's output is rejected by a validator."""

    def __init__(
        self,
        agent: str,
        validator: str,
        reason: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.agent = agent
        self.validator = validator
        self.reason = reason
        self.details = details or {}
        super().__init__(f"Agent '{agent}' rejected by '{validator}': {reason}")


class LLMProviderError(WorkflowError):
    """Raised when LLM provider fails."""

    def __init__(
        self,
        message: str,
        provider: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.provider = provider
        self.details = details or {}
        super().__init__(message)


class FileGenerationError(WorkflowError):
    """Raised when file generation fails."""

    def __init__(self, file_path: str, reason: str) -> None:
        self.file_path = file_path
        self.reason = reason
        super().__init__(f"File generation failed for '{file_path}': {reason}")


class InfiniteLoopDetectedError(WorkflowError):
    """Raised when workflow enters infinite loop (too many rejections)."""

    def __init__(
        self,
        agent_name: str = "",
        max_iterations: int = 3,
        current_state: str = "",
        rejection_count: int | None = None,
    ) -> None:
        self.agent_name = agent_name
        self.max_iterations = max_iterations
        self.current_state = current_state
        self.rejection_count = rejection_count or max_iterations
        message = f"Infinite loop detected: {self.rejection_count} iterations"
        if agent_name:
            message += f" in {agent_name}"
        message += f" (max: {max_iterations})"
        super().__init__(message)


class EscalatedError(WorkflowError):
    """Raised when no agent can fix a rejection, so a person must look."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"A person must look at this: {reason}")


class ConfigurationError(WorkflowError):
    """Raised when configuration is invalid."""

    def __init__(self, config_name: str, reason: str) -> None:
        self.config_name = config_name
        self.reason = reason
        super().__init__(f"Configuration error in '{config_name}': {reason}")
