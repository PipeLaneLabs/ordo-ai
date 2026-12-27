"""How agents read a model's reply, and what they show the model."""

import json
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.agents.base_agent import BaseAgent, unfence
from src.agents.tier_0.deviation_handler import DeviationHandlerAgent
from src.agents.tier_1.strategy_validator import StrategyValidatorAgent
from src.agents.tier_3.software_engineer import SoftwareEngineerAgent
from src.agents.tier_4.product_validator import ProductValidatorAgent
from src.agents.tier_4.security_validator import SecurityValidatorAgent
from src.agents.tier_5.deployment import DeploymentAgent
from src.agents.tier_5.documentation import DocumentationAgent
from src.demo import ScriptedLLM
from src.exceptions import AgentRejectionError
from src.llm.base_client import LLMResponse
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.state import create_initial_state
from src.storage.workspace import Workspace

DOCUMENT = "# Architecture\n\n```\nA -> B\n```\n\n## Last section"
STATE = create_initial_state("replies", "Turn a title into a slug", "trace")


def reply(content: str) -> LLMResponse:
    return LLMResponse(
        content=content,
        model="m",
        tokens_used=1,
        tokens_prompt=1,
        tokens_completion=0,
        cost_usd=0.0,
        latency_ms=1,
        provider="p",
        finish_reason="stop",
    )


def make(agent: type[BaseAgent], root: Path) -> Any:
    settings: Any = SimpleNamespace(human_approval_timeout=1)
    return agent(ScriptedLLM(), BudgetGuard(), settings, workspace=Workspace(root))


@pytest.mark.parametrize(
    "text",
    [
        DOCUMENT,
        f"```markdown\n{DOCUMENT}\n```",
        f"```\n{DOCUMENT}\n```\n",
        f"Here is the document:\n\n```markdown\n{DOCUMENT}\n```",
    ],
)
def test_a_document_keeps_everything_after_its_first_code_block(text: str) -> None:
    assert unfence(text) == DOCUMENT


@pytest.mark.asyncio
async def test_code_with_a_fence_in_its_docstring_is_kept_whole(tmp_path: Path) -> None:
    code = 'def f() -> None:\n    """Do it.\n\n    ```\n    f()\n    ```\n    """\n'

    result = await make(SoftwareEngineerAgent, tmp_path)._parse_output(
        reply(f"```python:src/f.py\n{code}```\n"), STATE
    )

    assert result["code_files"] == {"src/f.py": code}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "agent", [ProductValidatorAgent, DocumentationAgent, SecurityValidatorAgent]
)
async def test_agents_that_judge_or_describe_code_see_it(
    agent: type[BaseAgent], tmp_path: Path
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "slug.py").write_text("SEPARATOR = '-'\n")

    assert "SEPARATOR = '-'" in await make(agent, tmp_path)._build_prompt(STATE)


@pytest.mark.asyncio
async def test_deployment_sees_which_files_exist(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'slug'\n")

    prompt = await make(DeploymentAgent, tmp_path)._build_prompt(STATE)

    assert "name = 'slug'" in prompt
    for service in ("Chainlit", "MinIO", "PostgreSQL", "Grafana"):
        assert service not in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("def f(x: int) -> int:\n    return x\n", "APPROVED"),
        ("def f(x: str) -> object:\n    return eval(x)\n", "REJECTED"),
        ("def f(x: str) -> object:\n    return eval(x)  # nosec\n", "REJECTED"),
    ],
)
async def test_the_scanner_beats_an_approving_model(
    code: str, status: str, tmp_path: Path
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "f.py").write_text(code)

    result = await make(SecurityValidatorAgent, tmp_path)._parse_output(
        reply("# Report\n\n**Overall Status:** APPROVED\n"), STATE
    )

    assert result["security_status"] == status
    assert bool(result["security_findings"]) is (status == "REJECTED")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "target"),
    [
        ({"target_agent": "SecurityValidator"}, "tier_3_engineer"),
        ({"target_agent": "ProductValidator"}, "tier_4_product"),
        ({"target_agent": "Documentation"}, "tier_5_docs"),
        ({"target_agent": "StaticAnalysisAgent"}, "tier_3_engineer"),
        ({"target_agent": "StrategyValidator"}, "tier_1_requirements"),
        ({"target_agent": "QualityEngineer"}, "tier_3_quality"),
        ({}, "tier_3_engineer"),
        ("not an object", "tier_3_engineer"),
    ],
)
async def test_rejected_work_goes_to_an_agent_that_can_change_it(
    answer: object, target: str, tmp_path: Path
) -> None:
    result = await make(DeviationHandlerAgent, tmp_path)._parse_output(
        reply(json.dumps(answer)), STATE
    )

    assert result["routing_decision"]["target_agent"] == target


class _Replies(ScriptedLLM):
    """Gives the listed replies in order, and keeps the prompts."""

    def __init__(self, *replies: str) -> None:
        super().__init__()
        self.prompts: list[str] = []
        self._replies = list(replies)

    async def generate(self, prompt: str, *_args: Any, **_kwargs: Any) -> LLMResponse:
        self.prompts.append(prompt)
        return reply(self._replies.pop(0))


def _readme(example: str) -> str:
    return f'<FILE name="README.md">\n# Slug\n\n```python\n{example}\n```\n</FILE>'


@pytest.mark.asyncio
async def test_a_wrong_example_is_repaired_without_a_rejection(tmp_path: Path) -> None:
    agent = make(DocumentationAgent, tmp_path)
    agent.llm_client = _Replies(
        _readme("Expense(payer: str, amount_cents: int)"), _readme("print(1 + 1)")
    )

    state = await agent.execute(STATE)

    assert state["partial_artifacts"]["example_problems"] == []
    repair = agent.llm_client.prompts[1]
    assert "invalid syntax" in repair
    assert "Your previous version" in repair
    assert "Expense(payer: str, amount_cents: int)" in repair
    assert state["budget_used_tokens"] == 2  # Both replies were paid for


@pytest.mark.asyncio
async def test_examples_that_stay_wrong_reach_the_gate(tmp_path: Path) -> None:
    agent = make(DocumentationAgent, tmp_path)
    agent.llm_client = _Replies(*[_readme("assert 1 == 2")] * 3)

    state = await agent.execute(STATE)

    assert "AssertionError" in str(state["partial_artifacts"]["example_problems"])
    assert len(agent.llm_client.prompts) == 3


@pytest.mark.asyncio
async def test_a_wrong_document_does_not_pass_by_being_left_out(tmp_path: Path) -> None:
    agent = make(DocumentationAgent, tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/API_REFERENCE.md").write_text("```python\nassert False\n```\n")

    result = await agent._parse_output(reply(_readme("print(1)")), STATE)

    assert "docs/API_REFERENCE.md" in result["example_problems"][0]


REVIEW = """# Requirements Validation Report

**Decision:** REJECTED

### Must-Fix (Blocking Issues)
1. **Remainder:** FR-001 and FR-003 disagree for 100 cents and 3 people

### Should-Fix (High Priority)
1. Read amounts as text

### Consider (Medium Priority)
1. Nothing else
"""


@pytest.mark.asyncio
async def test_a_second_review_starts_from_the_first_one(tmp_path: Path) -> None:
    reviewer = make(StrategyValidatorAgent, tmp_path)
    assert "Earlier Version" not in await reviewer._build_prompt(STATE)

    with pytest.raises(AgentRejectionError) as rejection:
        await reviewer._parse_output(reply(REVIEW), STATE)
    assert len(rejection.value.details["blocking_issues"]) == 1

    prompt = await reviewer._build_prompt(STATE)
    assert "Earlier Version" in prompt
    assert "- **Remainder:** FR-001 and FR-003 disagree" in prompt
    assert "- Read amounts as text" not in prompt


@pytest.mark.asyncio
async def test_smaller_points_of_the_review_reach_the_engineer(tmp_path: Path) -> None:
    (tmp_path / "VALIDATION_REPORT.md").write_text(REVIEW)

    prompt = await make(SoftwareEngineerAgent, tmp_path)._build_prompt(STATE)

    assert "- Read amounts as text\n" in prompt
    assert "Nothing else" not in prompt


@pytest.mark.asyncio
async def test_a_wrong_example_names_the_real_value(tmp_path: Path) -> None:
    """Without it, the agent can only guess again."""
    readme = "```python\nshares = [4, 3, 3]\nassert shares == [4, 4, 2]\n```"
    result = await make(DocumentationAgent, tmp_path)._parse_output(
        reply(f'<FILE name="README.md">\n{readme}\n</FILE>'), STATE
    )
    [problem] = result["example_problems"]
    assert "shares == [4, 4, 2] is wrong. The left side is [4, 3, 3]" in problem


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code", ["assert [1] == [1]", "assert True", 'assert 1 == 1, "one"']
)
async def test_a_right_example_passes(code: str, tmp_path: Path) -> None:
    result = await make(DocumentationAgent, tmp_path)._parse_output(
        reply(f'<FILE name="README.md">\n```python\n{code}\n```\n</FILE>'), STATE
    )
    assert result["example_problems"] == []


@pytest.mark.asyncio
async def test_an_example_that_is_not_python_fails(tmp_path: Path) -> None:
    result = await make(DocumentationAgent, tmp_path)._parse_output(
        reply('<FILE name="README.md">\n```python\nx = = 1\n```\n</FILE>'), STATE
    )
    assert "SyntaxError" in result["example_problems"][0]


@pytest.mark.asyncio
async def test_agents_know_which_libraries_they_can_import(tmp_path: Path) -> None:
    prompts: list[str] = []

    class Listening(ScriptedLLM):
        async def generate(self, prompt: str, *args: Any, **kwargs: Any) -> LLMResponse:
            prompts.append(prompt)
            return reply("```python:src/f.py\nX = 1\n```\n")

    agent = make(SoftwareEngineerAgent, tmp_path)
    agent.llm_client = Listening()
    await agent.execute(STATE)
    named = prompts[0].split("only these packages: ")[1].split(". Nothing")[0]
    assert "pytest" in named.split(", ")
    assert "hypothesis" not in named
    for name in named.split(", "):
        import_module(name)
