"""What every agent does: ask within the budget, pay, and keep the result."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.agents.base_agent import BaseAgent
from src.exceptions import (
    AgentRejectionError,
    BudgetExhaustedError,
    FileGenerationError,
)
from src.llm.base_client import LLMResponse
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.state import WorkflowState
from tests.mocks.agents import STATE, make, reply


class Writer(BaseAgent):
    """Stores the reply as the requirements."""

    output_document = "REQUIREMENTS.md"

    async def _build_prompt(self, state: WorkflowState, **kwargs: object) -> str:
        return "Write the requirements."

    async def _parse_output(
        self, response: LLMResponse, state: WorkflowState
    ) -> dict[str, Any]:
        await self._write_file("REQUIREMENTS.md", response.content)
        return {"requirements": response.content}


CUT_OFF = reply("Half of it", finish_reason="length")


async def test_a_result_is_paid_for_and_kept(tmp_path: Path) -> None:
    agent = make(Writer, tmp_path, "FR-001")

    state = await agent.execute(STATE)

    assert state["requirements"] == "FR-001"
    assert state["partial_artifacts"] == {"requirements": "FR-001"}
    assert state["current_agent"] == "Writer"
    assert (state["budget_used_tokens"], state["budget_used_usd"]) == (1, 0.01)
    assert agent.budget_guard.current_month_used_usd == 0.01
    assert STATE["requirements"] == ""  # The given state is not changed


async def test_no_call_is_made_without_budget(tmp_path: Path) -> None:
    agent = make(Writer, tmp_path, "FR-001")
    agent.budget_guard = BudgetGuard(max_monthly_budget_usd=0.0001)

    with pytest.raises(BudgetExhaustedError):
        await agent.execute(STATE)

    assert agent.llm_client.prompts == []


async def test_an_answer_that_is_cut_off_is_asked_for_again(tmp_path: Path) -> None:
    agent = make(Writer, tmp_path, CUT_OFF, "Short")

    state = await agent.execute(STATE)

    assert state["requirements"] == "Short"
    assert state["budget_used_tokens"] == 2
    first, second = agent.llm_client.limits
    assert second == 2 * first


async def test_half_an_answer_is_never_used(tmp_path: Path) -> None:
    agent = make(Writer, tmp_path, CUT_OFF, CUT_OFF)

    with pytest.raises(AgentRejectionError, match="cut off twice") as error:
        await agent.execute(STATE)

    assert not (tmp_path / "REQUIREMENTS.md").exists()
    assert error.value.charged_state
    assert error.value.charged_state["budget_used_tokens"] == 2


async def test_a_rejected_agent_sees_why_and_what_it_wrote(tmp_path: Path) -> None:
    (tmp_path / "REQUIREMENTS.md").write_text("The old version")
    agent = make(Writer, tmp_path, "The new version")

    await agent.execute(
        {
            **STATE,
            "blocking_issues": ["FR-001 is vague"],
            "routing_decision": {"root_cause": "No unit is named"},
        }
    )

    [prompt] = agent.llm_client.prompts
    for text in ("- FR-001 is vague", "No unit is named", "The old version"):
        assert text in prompt


@pytest.mark.parametrize("name", ["../outside.md", "/tmp/outside.md", ""])  # noqa: S108
async def test_an_agent_cannot_leave_its_folder(name: str, tmp_path: Path) -> None:
    agent = make(Writer, tmp_path)
    with pytest.raises(FileGenerationError):
        await agent._write_file(name, "x")
    with pytest.raises(FileGenerationError):
        await agent._read_if_exists(name)


async def test_a_file_that_is_not_text_does_not_stop_an_agent(tmp_path: Path) -> None:
    (tmp_path / "data.py").write_bytes(b"\xff\xfe\x00")
    assert await make(Writer, tmp_path)._read_if_exists("data.py") is None
    assert await make(Writer, tmp_path)._read_if_exists("missing.py") is None
