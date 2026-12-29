"""Real agents with a scripted model, in a real folder."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from src.agents.base_agent import BaseAgent
from src.demo import ScriptedLLM
from src.llm.base_client import LLMResponse
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.state import create_initial_state
from src.storage.workspace import Workspace

STATE = create_initial_state("replies", "Turn a title into a slug")


def reply(content: str, finish_reason: str = "stop") -> LLMResponse:
    """Build a model's reply that cost one token and one cent."""
    return LLMResponse(
        content=content,
        model="m",
        tokens_used=1,
        tokens_prompt=1,
        tokens_completion=0,
        cost_usd=0.01,
        provider="p",
        finish_reason=finish_reason,
    )


class Replies(ScriptedLLM):
    """Gives the listed replies in order, and keeps the prompts."""

    def __init__(self, *replies: str | LLMResponse) -> None:
        super().__init__()
        self.prompts: list[str] = []
        self.limits: list[int] = []
        self._replies = list(replies)

    async def generate(
        self, prompt: str, max_tokens: int = 0, *_args: Any, **_kwargs: Any
    ) -> LLMResponse:
        self.prompts.append(prompt)
        self.limits.append(max_tokens)
        answer = self._replies.pop(0)
        return reply(answer) if isinstance(answer, str) else answer


def make(agent: type[BaseAgent], root: Path, *replies: str | LLMResponse) -> Any:
    """Build an agent that works in ``root`` and gets the given replies."""
    settings: Any = SimpleNamespace()
    return agent(Replies(*replies), BudgetGuard(), settings, workspace=Workspace(root))
