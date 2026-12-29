"""The agents of tiers 1 and 2: each turns earlier documents into the next one."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.agents.base_agent import BaseAgent
from src.agents.tier_1.requirements_strategy import RequirementsStrategyAgent
from src.agents.tier_1.solution_architect import SolutionArchitectAgent
from src.agents.tier_1.strategy_validator import StrategyValidatorAgent
from src.agents.tier_2.dependency_resolver import DependencyResolverAgent
from src.agents.tier_2.implementation_planner import ImplementationPlannerAgent
from src.agents.tier_2.infrastructure_setup import InfrastructureSetupAgent
from src.agents.tier_2.observability import ObservabilityAgent
from src.exceptions import AgentRejectionError
from tests.mocks.agents import STATE, make, reply

DOCUMENTS = (
    "REQUIREMENTS.md",
    "VALIDATION_REPORT.md",
    "ARCHITECTURE.md",
    "TASKS.md",
    "DEPENDENCIES.md",
)


@pytest.mark.parametrize(
    ("agent", "document", "field"),
    [
        (RequirementsStrategyAgent, "REQUIREMENTS.md", "requirements"),
        (SolutionArchitectAgent, "ARCHITECTURE.md", "architecture"),
        (ImplementationPlannerAgent, "TASKS.md", "tasks"),
        (DependencyResolverAgent, "DEPENDENCIES.md", "dependencies"),
        (InfrastructureSetupAgent, "INFRASTRUCTURE.md", "infrastructure"),
        (ObservabilityAgent, "OBSERVABILITY.md", "observability"),
    ],
)
async def test_a_document_is_saved_without_its_fence(
    agent: type[BaseAgent], document: str, field: str, tmp_path: Path
) -> None:
    for name in DOCUMENTS:
        (tmp_path / name).write_text(f"Text of {name}")
    text = "# Title\n\n## Part\n\nCafé"

    state = await make(agent, tmp_path, f"```markdown\n{text}\n```").execute(STATE)

    assert (tmp_path / document).read_text("utf-8") == text
    assert dict(state)[field] == text


@pytest.mark.parametrize(
    ("agent", "read"),
    [
        (SolutionArchitectAgent, ["REQUIREMENTS.md", "VALIDATION_REPORT.md"]),
        (StrategyValidatorAgent, ["REQUIREMENTS.md"]),
        (ImplementationPlannerAgent, ["ARCHITECTURE.md", "REQUIREMENTS.md"]),
        (DependencyResolverAgent, ["TASKS.md", "ARCHITECTURE.md"]),
        (InfrastructureSetupAgent, ["ARCHITECTURE.md", "DEPENDENCIES.md"]),
        (ObservabilityAgent, ["ARCHITECTURE.md", "TASKS.md", "REQUIREMENTS.md"]),
    ],
)
async def test_an_agent_reads_the_documents_it_builds_on(
    agent: type[BaseAgent], read: list[str], tmp_path: Path
) -> None:
    for name in DOCUMENTS:
        (tmp_path / name).write_text(f"Text of {name}")

    prompt = await make(agent, tmp_path)._build_prompt(STATE)

    for name in read:
        assert f"Text of {name}" in prompt


async def test_the_first_agent_gets_the_words_of_the_user(tmp_path: Path) -> None:
    prompt = await make(RequirementsStrategyAgent, tmp_path)._build_prompt(STATE)
    assert STATE["user_request"] in prompt


@pytest.mark.parametrize(
    ("agent", "document"),
    [
        (ImplementationPlannerAgent, "ARCHITECTURE.md"),
        (DependencyResolverAgent, "TASKS.md"),
        (InfrastructureSetupAgent, "ARCHITECTURE.md"),
        (ObservabilityAgent, "ARCHITECTURE.md"),
    ],
)
async def test_an_agent_does_not_guess_a_missing_document(
    agent: type[BaseAgent], document: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match=f"{document} not found"):
        await make(agent, tmp_path)._build_prompt(STATE)


@pytest.mark.parametrize(
    "report",
    [
        "**Decision:** APPROVED\n**Blocking Issues:** 0",
        "**Status:** approved",
        "**Decision:** APPROVED\n### Must-Fix (Blocking Issues)\n1. None",
        "**Decision:** APPROVED\n### Should-Fix\n1. Name the unit",
    ],
)
async def test_the_requirements_pass_without_a_blocker(
    report: str, tmp_path: Path
) -> None:
    result = await make(StrategyValidatorAgent, tmp_path)._parse_output(
        reply(report), STATE
    )
    assert result["validation_status"] == "APPROVED"
    assert (tmp_path / "VALIDATION_REPORT.md").read_text() == report


@pytest.mark.parametrize(
    "report",
    [
        "",
        "It looks good to me",
        "**Decision:** REJECTED",
        "**Decision:** [APPROVED or REJECTED]",
        "**Decision:** APPROVED\n**Blocking Issues:** 1",
        "**Decision:** APPROVED\n### Must-Fix\n1. FR-001 and FR-002 disagree",
        "**Decision:** REJECTED\n**Status:** APPROVED",
    ],
)
async def test_any_doubt_rejects_the_requirements(report: str, tmp_path: Path) -> None:
    with pytest.raises(AgentRejectionError):
        await make(StrategyValidatorAgent, tmp_path)._parse_output(reply(report), STATE)


@pytest.mark.parametrize(
    ("text", "rejected"),
    [
        # Both forms are from runs with a real model.
        ("**License Policy:** MIT (NO GPL)\n- [x] No GPL licenses detected", False),
        ("(NO GPL)\n| GPL | 0 | ✅ NONE FOUND | - |", False),
        ("| foo | 1.0 | GPL-3.0 | Parser |\n| GPL | 0 | ✅ NONE FOUND | - |", True),
        ("| foo | 1.0 | LGPL | Parser |", True),
        ("| GPL | 1 | foo |", True),
        ("| GPL | ❌ NONE FOUND | N/A |\n- [x] No GPL licenses detected", False),
        ("| GPL-3.0 | ✅ | None |", False),
        ("| GPL | ❌ NOT ALLOWED | foo |", True),
        ("| foo | 1.0 | GPL | - |", True),
    ],
)
async def test_only_a_gpl_package_is_a_licence_issue(
    text: str, rejected: bool, tmp_path: Path
) -> None:
    result = await make(DependencyResolverAgent, tmp_path)._parse_output(
        reply(text), STATE
    )
    assert result["has_license_issues"] is rejected


@pytest.mark.parametrize(
    ("text", "issues"),
    [("Critical Issues: 0", False), ("Critical Issues: 2", True), ("", True)],
)
async def test_a_missing_security_count_is_an_issue(
    text: str, issues: bool, tmp_path: Path
) -> None:
    result = await make(DependencyResolverAgent, tmp_path)._parse_output(
        reply(text), STATE
    )
    assert result["has_security_issues"] is issues
