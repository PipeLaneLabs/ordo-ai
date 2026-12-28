"""Base agent abstract class for all 16 workflow agents.

Provides template method pattern for agent execution with:
- Budget reservation and tracking
- LLM interaction
- State management
- File I/O helpers
"""

import re
import sys
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import Any, ClassVar

import aiofiles
import structlog

from src.config import Settings
from src.exceptions import AgentRejectionError, WorkflowError
from src.llm.base_client import BaseLLMClient, LLMResponse
from src.observability.metrics import llm_cost_usd_total, llm_tokens_consumed_total
from src.observability.trace import LogKind, StageTrace, Trace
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

# Every agent gets these with its prompt.
PROJECT_RULES = """

## Rules for this project

- The product is Python 3.12 code, checked with Black, Ruff, mypy and pytest. Do not
  choose another language, or leave the choice open.
- Nobody can answer questions during the run. Where the request leaves something open,
  make the simplest sensible choice and record it as an assumption.
- Match the size of your answer to the request. A small function needs a short
  document: leave out sections that do not apply, and add no features that were not
  asked for.
- Never claim that a tool, scan or test was run. You cannot run any.
"""

# What a generated project can use besides the standard library: its checks run without a
# network, so nothing can be installed for them.
_LIBRARIES = (
    "aiofiles",
    "fastapi",
    "httpx",
    "prometheus_client",
    "pydantic",
    "pydantic_settings",
    "pytest",
    "pytest_asyncio",
    "sqlalchemy",
    "structlog",
)


def available_libraries() -> list[str]:
    """Return the libraries that generated code and its tests can import here."""
    return [name for name in _LIBRARIES if find_spec(name)]


# The model ran out of room before it finished.
_CUT_OFF = "length"

# Enough for a small project; a longer listing says what it leaves out.
_MAX_LISTED_FILES = 50

# One whole reply inside a Markdown fence. Greedy: a document may hold fences itself.
_FENCED_REPLY = re.compile(r"^```[^\n]*\n(.*)\n```", re.DOTALL | re.MULTILINE)

logger = structlog.get_logger()


def unfence(reply: str) -> str:
    """Return the document in a reply, without a fence around the whole of it."""
    text = reply.strip()
    # A reply that starts with its heading is the document; its fences are its own.
    match = None if text.startswith("#") else _FENCED_REPLY.search(text)
    return match[1].strip() if match else text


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
    # The document this agent writes, which it gets back when it must redo the work.
    output_document: ClassVar[str | None] = None

    def __init__(
        self,
        llm_client: BaseLLMClient,
        budget_guard: BudgetGuard,
        settings: Settings,
        *,
        name: str | None = None,
        token_budget: int | None = None,
        workspace: Workspace | None = None,
        trace: StageTrace | None = None,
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
            trace: Records the model calls for people to read (default: kept nowhere)
        """
        self.name = name or type(self).__name__
        self.llm_client = llm_client
        self.budget_guard = budget_guard
        self.settings = settings
        self.token_budget = token_budget or self.default_token_budget
        self.workspace = workspace or Workspace(Path())
        self.trace = trace or Trace().for_stage(self.name)

    async def execute(
        self,
        state: WorkflowState,
        **kwargs: object,
    ) -> WorkflowState:
        """Execute agent workflow (template method).

        1. Build agent-specific prompt, with the reasons for any rejection
        2. Call the LLM within the budget
        3. Parse LLM output
        4. Update workflow state

        Args:
            state: Current workflow state
            **kwargs: Additional agent-specific parameters

        Returns:
            Updated workflow state

        Raises:
            BudgetExhaustedError: If budget limits exceeded
            AgentRejectionError: If agent rejects task, or its reply is cut off twice
        """
        prompt = await self._build_prompt(state, **kwargs)
        prompt += (
            f"{PROJECT_RULES}- The code and its tests can import the standard library "
            f"and only these packages: {', '.join(available_libraries())}. Nothing "
            "else can be installed, so do not use or require it.\n"
            f"- Today is {datetime.now(UTC):%Y-%m-%d}.\n"
        )
        prompt += await self._rework_notes(state)

        response, charged_state = await self._call_llm(prompt, self.token_budget, state)
        if response.finish_reason == _CUT_OFF:
            logger.warning("llm_reply_cut_off", agent=self.name)
            response, charged_state = await self._call_llm(
                f"{prompt}\n\nYour last answer was cut off because it was too long. "
                "Give a complete and much shorter answer.",
                self.token_budget * 2,
                charged_state,
            )

        try:
            if response.finish_reason == _CUT_OFF:
                # Half an answer is not a verdict or a finished file.
                raise AgentRejectionError(
                    agent=self.name,
                    validator=self.name,
                    reason=f"The reply of {self.name} was cut off twice",
                )
            result = await self._parse_output(response, state)
        except WorkflowError as e:
            # The rejected work was still paid for.
            e.charged_state = charged_state
            raise

        updated_state = self._update_state(charged_state, result)
        updated_state["current_agent"] = self.name
        updated_state["state_version"] = state.get("state_version", 1) + 1

        return updated_state

    async def _call_llm(
        self, prompt: str, max_tokens: int, state: WorkflowState
    ) -> tuple[LLMResponse, WorkflowState]:
        """Call the LLM within the budget; return its reply and the charged state."""
        estimated_cost = self._estimate_cost()
        self.budget_guard.reserve_budget(
            operation_name=f"{self.name}.execute",
            estimated_tokens=max_tokens,
            estimated_cost_usd=estimated_cost,
            workflow_state=state,
        )

        with self.trace.record(
            LogKind.MODEL, self.llm_client.default_model, prompt
        ) as step:
            response = await self.llm_client.generate(
                prompt=prompt,
                max_tokens=max_tokens,
                temperature=self._get_temperature(),
                **self._get_llm_kwargs(),
            )
            cut_off = response.finish_reason == _CUT_OFF
            step.finish(
                response.content,
                note="The reply was cut off: it was too long" if cut_off else "",
                tokens=(response.tokens_prompt, response.tokens_completion),
                cost_usd=response.cost_usd,
            )

        # Record actual usage, before parsing can reject the output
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
        return response, charged_state

    async def _rework_notes(self, state: WorkflowState) -> str:
        """Tell an agent that must redo its work what was wrong with it."""
        issues = state.get("blocking_issues")
        if not issues:
            return ""
        cause = (state.get("routing_decision") or {}).get("root_cause", "")
        notes = "\n\n## This work was rejected: fix these problems\n\n"
        notes += "\n".join(f"- {issue}" for issue in issues)
        if cause:
            notes += f"\n\nCause: {cause}"
        previous = await self._previous_work(state)
        if previous:
            notes += (
                "\n\n### Your previous version\n\nChange what the problems need, and "
                f"answer with the complete corrected version.\n\n{previous}"
            )
        return notes

    async def _previous_work(self, _state: WorkflowState) -> str:
        """Return what this agent wrote before, if it is known."""
        if self.output_document is None:
            return ""
        return await self._read_if_exists(self.output_document) or ""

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

    async def _format_python(self) -> None:
        """Fix the layout and import order of the generated code without a model."""
        for command in (
            ["ruff", "check", "--fix", "."],
            ["black", "."],
        ):
            await self.workspace.run([sys.executable, "-m", *command])

    async def _reread(self, files: dict[str, str]) -> dict[str, str]:
        """Return the files as they are on disk now."""
        return {
            path: await self._read_if_exists(path) or text
            for path, text in files.items()
        }

    async def _python_files(self, folder: str) -> str:
        """Return the generated Python files under a folder as labelled code blocks."""
        root = self.workspace.root
        paths = sorted((root / folder).rglob("*.py"))
        blocks = [
            f"#### {name}\n```python\n{text}\n```"
            for path in paths[:_MAX_LISTED_FILES]
            if (text := await self._read_if_exists(name := str(path.relative_to(root))))
        ]
        if len(paths) > _MAX_LISTED_FILES:
            blocks.append(f"{len(paths) - _MAX_LISTED_FILES} more files are not shown.")
        return "\n\n".join(blocks) or "None"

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
