"""Base agent abstract class for all 16 workflow agents.

Provides template method pattern for agent execution with:
- Budget reservation and tracking
- LLM interaction
- State management
- File I/O helpers
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar

import aiofiles
import structlog

from src.config import Settings
from src.exceptions import WorkflowError
from src.llm.base_client import BaseLLMClient, LLMResponse
from src.observability.metrics import llm_cost_usd_total, llm_tokens_consumed_total
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.state import WorkflowState, update_budget
from src.storage.workspace import Workspace


# Results with these keys are the workflow's shared documents and files.
_DOCUMENT_FIELDS = (
    "requirements",
    "architecture",
    "tasks",
    "dependencies",
    "infrastructure",
    "observability",
    "validation_report",
    "compliance_log",
    "quality_report",
    "security_report",
    "acceptance_report",
)
_FILE_FIELDS = ("code_files", "test_files")

logger = structlog.get_logger()


class BaseAgent(ABC):
    """Abstract base class for all workflow agents.

    Implements template method pattern:
    1. Reserve budget
    2. Build prompt (agent-specific)
    3. Call LLM
    4. Parse output (agent-specific)
    5. Record usage
    6. Update state

    Attributes:
        name: Agent name (e.g., "RequirementsStrategyAgent")
        llm_client: LLM provider client
        budget_guard: Budget tracking and enforcement
        settings: Application settings
        token_budget: Maximum tokens per execution
    """

    default_token_budget: ClassVar[int] = 4000

    def __init__(
        self,
        llm_client: BaseLLMClient,
        budget_guard: BudgetGuard,
        settings: Settings,
        *,
        name: str | None = None,
        token_budget: int | None = None,
        workspace: Workspace | None = None,
    ) -> None:
        """Initialize the agent.

        Args:
            llm_client: LLM client instance
            budget_guard: Budget guard instance
            settings: Application settings
            name: Agent identifier (default: the class name)
            token_budget: Maximum tokens per execution (default: the class default)
            workspace: Where the agent reads and writes files (default: the
                current directory)
        """
        self.name = name or type(self).__name__
        self.llm_client = llm_client
        self.budget_guard = budget_guard
        self.settings = settings
        self.token_budget = token_budget or self.default_token_budget
        self.workspace = workspace or Workspace(Path())

    async def execute(
        self,
        state: WorkflowState,
        **kwargs: object,
    ) -> WorkflowState:
        """Execute agent workflow (template method).

        1. Reserve budget for estimated token usage
        2. Build agent-specific prompt
        3. Call LLM provider
        4. Record actual token usage
        5. Parse LLM output
        6. Update workflow state

        Args:
            state: Current workflow state
            **kwargs: Additional agent-specific parameters

        Returns:
            Updated workflow state

        Raises:
            BudgetExhaustedError: If budget limits exceeded
            AgentRejectionError: If agent rejects task
        """
        # Step 1: Reserve budget
        estimated_cost = self._estimate_cost()
        self.budget_guard.reserve_budget(
            operation_name=f"{self.name}.execute",
            estimated_tokens=self.token_budget,
            estimated_cost_usd=estimated_cost,
            workflow_state=state,
        )

        # Step 2: Build prompt (agent-specific)
        prompt = await self._build_prompt(state, **kwargs)

        # Step 3: Call LLM
        response = await self.llm_client.generate(
            prompt=prompt,
            max_tokens=self.token_budget,
            temperature=self._get_temperature(),
            **self._get_llm_kwargs(),
        )

        # Step 4: Record actual usage, before parsing can reject the output
        self.budget_guard.record_usage(
            operation_name=f"{self.name}.execute",
            tokens_used=response.tokens_used,
            cost_usd=response.cost_usd,
            workflow_state=state,
        )
        self._record_metrics(response)
        charged_state = update_budget(
            state,
            tokens_consumed=response.tokens_used,
            cost_usd=response.cost_usd,
            agent_name=self.name,
        )

        # Step 5: Parse output (agent-specific)
        try:
            result = await self._parse_output(response, state)
        except WorkflowError as e:
            # The rejected work was still paid for.
            e.charged_state = charged_state
            raise

        # Step 6: Update state
        updated_state = self._update_state(charged_state, result)
        updated_state["current_agent"] = self.name
        updated_state["state_version"] = state.get("state_version", 1) + 1

        return updated_state

    def _record_metrics(self, response: LLMResponse) -> None:
        """Export the token use and cost of one LLM call."""
        labels = {
            "provider": response.provider,
            "model": response.model,
            "agent_name": self.name,
        }
        for direction, tokens in (
            ("input", response.tokens_prompt),
            ("output", response.tokens_completion),
        ):
            llm_tokens_consumed_total.labels(**labels, token_type=direction).inc(tokens)
        llm_cost_usd_total.labels(**labels).inc(response.cost_usd)

    @abstractmethod
    async def _build_prompt(
        self,
        state: WorkflowState,
        **kwargs: object,
    ) -> str:
        """Build agent-specific prompt from state and context.

        Args:
            state: Current workflow state
            **kwargs: Additional parameters

        Returns:
            Formatted prompt string
        """

    @abstractmethod
    async def _parse_output(
        self,
        response: LLMResponse,
        state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse LLM response into structured output.

        Args:
            response: LLM response object
            state: Current workflow state

        Returns:
            Parsed result dictionary

        Raises:
            AgentRejectionError: If output indicates rejection
        """

    def _update_state(
        self,
        state: WorkflowState,
        result: dict[str, Any],
    ) -> WorkflowState:
        """Update workflow state with agent results.

        Every result goes to partial_artifacts. Documents and files are also copied
        to their own state fields, where later agents and the API read them. The
        given state is not modified.

        Args:
            state: Current workflow state
            result: Parsed agent results

        Returns:
            Updated workflow state
        """
        updated = state.copy()
        updated["partial_artifacts"] = {**state.get("partial_artifacts", {}), **result}
        fields: dict[str, Any] = {
            key: result[key]
            for key in _DOCUMENT_FIELDS
            if isinstance(result.get(key), str)
        }
        for key in _FILE_FIELDS:
            if result.get(key):
                existing: dict[str, str] = state.get(key) or {}  # type: ignore[assignment]
                fields[key] = {**existing, **result[key]}
        updated.update(fields)  # type: ignore[typeddict-item]
        return updated

    def _get_temperature(self) -> float:
        """Get LLM temperature for this agent.

        Default: 0.7 (balanced)
        Override for agent-specific temperatures.

        Returns:
            Temperature value (0.0-1.0)
        """
        return 0.7

    def _get_llm_kwargs(self) -> dict[str, Any]:
        """Get additional LLM parameters for this agent.

        Override for agent-specific parameters (stop sequences, etc.)

        Returns:
            Additional LLM parameters
        """
        return {}

    def _estimate_cost(self) -> float:
        """Estimate cost for this agent execution.

        Default uses token_budget with average cost.
        Override for better estimation.

        Returns:
            Estimated cost in USD
        """
        # Rough estimate: $1 per 1M tokens average
        return (self.token_budget / 1_000_000) * 1.0

    async def _read_if_exists(self, filename: str) -> str | None:
        """Read file content if it exists.

        Helper for reading optional workflow artifacts.

        Args:
            filename: File name (relative to workspace)

        Returns:
            File content or None if not found
        """
        file_path = self.workspace.resolve(filename)
        if not file_path.exists():
            return None

        try:
            async with aiofiles.open(file_path, encoding="utf-8") as f:
                return await f.read()
        except OSError as e:
            logger.warning("artifact_read_failed", file=filename, error=str(e))
            return None

    async def _write_file(self, filename: str, content: str) -> None:
        """Write content to file.

        Creates parent directories if needed.

        Args:
            filename: File name (relative to workspace)
            content: Content to write

        Raises:
            OSError: On write failures
        """
        file_path = self.workspace.resolve(filename)
        file_path.parent.mkdir(parents=True, exist_ok=True)

        async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
            await f.write(content)

    async def _append_to_file(self, filename: str, content: str) -> None:
        """Append content to file.

        Creates file and parent directories if needed.

        Args:
            filename: File name (relative to workspace)
            content: Content to append

        Raises:
            OSError: On write failures
        """
        file_path = self.workspace.resolve(filename)
        file_path.parent.mkdir(parents=True, exist_ok=True)

        async with aiofiles.open(file_path, "a", encoding="utf-8") as f:
            await f.write(content)

    def _check_file_exists(self, filename: str) -> bool:
        """Check if file exists.

        Args:
            filename: File name (relative to workspace)

        Returns:
            True if file exists, False otherwise
        """
        return self.workspace.resolve(filename).exists()
