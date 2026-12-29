"""The agents that check: a tool's result beats what the model says about it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.agents.tier_3.static_analysis import StaticAnalysisAgent
from src.agents.tier_4.product_validator import ProductValidatorAgent
from src.agents.tier_4.security_validator import SecurityValidatorAgent
from src.storage.workspace import Workspace
from tests.mocks.agents import STATE, make, reply

APPROVED = '```json\n{"status": "APPROVED"}\n```'
REJECTED = '```json\n{"status": "REJECTED", "critical_issues": ["Style"]}\n```'
GOOD = '"""Double."""\n\n\ndef double(x: int) -> int:\n    """Double it."""\n    return 2 * x\n'
BRANCHES = "".join(f"    if x == {n}:\n        return {n}\n" for n in range(11))


@pytest.mark.parametrize(
    ("code", "answer", "status", "tool"),
    [
        (GOOD, APPROVED, "APPROVED", None),
        (GOOD, REJECTED, "APPROVED", None),
        (GOOD, "No verdict", "ERROR", None),
        (GOOD, "```json\n{broken\n```", "ERROR", None),
        (GOOD, "```json\n[1]\n```", "ERROR", None),
        ("def f(x: int) -> str:\n    return x\n", APPROVED, "REJECTED", "mypy"),
        ("def f() -> int:\n    return missing\n", APPROVED, "REJECTED", "ruff"),
        ("def f(:\n", APPROVED, "REJECTED", "black"),
        (
            f"def f(x: int) -> int:\n{BRANCHES}    return 0\n",
            APPROVED,
            "REJECTED",
            "radon",
        ),
    ],
    ids=[
        "clean",
        "rejected on taste",
        "no verdict",
        "broken verdict",
        "verdict that is a list",
        "wrong type",
        "unknown name",
        "syntax error",
        "too complex",
    ],
)
async def test_the_tools_decide_about_the_code(
    code: str, answer: str, status: str, tool: str | None, tmp_path: Path
) -> None:
    root = Workspace.create(tmp_path).root
    (root / "src").mkdir()
    (root / "src/f.py").write_text(code)

    state = await make(StaticAnalysisAgent, root, answer).execute(STATE)

    result = state["partial_artifacts"]
    assert result["status"] == status, result
    if tool:
        assert any(issue.startswith(tool) for issue in result["critical_issues"])


@pytest.mark.parametrize("fence", ["markdown:COMPLIANCE_LOG.md", "markdown"])
async def test_the_compliance_log_is_saved(fence: str, tmp_path: Path) -> None:
    await make(StaticAnalysisAgent, tmp_path)._parse_output(
        reply(f"```{fence}\n# Log\n```\n{APPROVED}"), STATE
    )
    assert (tmp_path / "COMPLIANCE_LOG.md").read_text() == "# Log\n"


@pytest.mark.parametrize("tool", ["black", "ruff", "mypy"])
async def test_a_tool_that_could_not_run_is_a_rejection(
    tool: str, tmp_path: Path
) -> None:
    run = {"command": tool, "return_code": -1, "stdout": "", "stderr": "missing"}
    state: Any = {**STATE, "tool_results": {tool: run}}

    result = await make(StaticAnalysisAgent, tmp_path)._parse_output(
        reply(APPROVED), state
    )

    assert result["status"] == "REJECTED"
    assert result["critical_issues"] == [f"{tool}: missing"]


@pytest.mark.parametrize(
    ("report", "status", "critical"),
    [
        ("**Overall Status:** ✅ APPROVED\n**Critical Issues (P0):** 0", "APPROVED", 0),
        ("**Overall Status:** ✅ APPROVED\n**Critical Issues (P0):** 1", "REJECTED", 1),
        (
            "**Overall Status:** ✅ APPROVED\n\n## Critical Issues (P0) - BLOCKING\n"
            "### Issue #1: Key\n### Issue #2: SQL\n\n## High\n### Issue #1: Log",
            "REJECTED",
            2,
        ),
        ("**Overall Status:** ❌ REJECTED", "REJECTED", 0),
        ("All fine", "REJECTED", 0),
        ("", "REJECTED", 0),
    ],
)
async def test_the_security_gate_needs_a_clear_approval(
    report: str, status: str, critical: int, tmp_path: Path
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/f.py").write_text(GOOD)

    result = await make(SecurityValidatorAgent, tmp_path)._parse_output(
        reply(report), STATE
    )

    assert result["security_status"] == status
    assert result["critical_issues"] == critical
    assert (tmp_path / "SECURITY_REPORT.md").read_text("utf-8") == report


async def test_the_security_check_says_how_much_it_left_out(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    for number in range(25):
        (tmp_path / "src" / f"part_{number}.py").write_text("X = 1\n")
    (tmp_path / "src/data.py").write_bytes(b"\xff\xfe")
    (tmp_path / "SECURITY_REPORT.md").write_text("The earlier report")

    prompt = await make(SecurityValidatorAgent, tmp_path)._build_prompt(STATE)

    assert "Showing 20 of 26 files" in prompt
    assert "The earlier report" in prompt


def acceptance(check: str, status: str = "✅ APPROVED") -> str:
    return (
        "```python:tests/acceptance/test_acceptance.py\n"
        f"def test_it() -> None:\n    {check}\n```\n\n"
        f"# Product Acceptance Report\n\n**Overall Status:** {status}\n"
        "**Functional Requirements Met:** 4/5\n"
    )


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (acceptance("assert 1 + 1 == 2"), "APPROVED"),
        (acceptance("assert 1 + 1 == 3"), "REJECTED"),
        (acceptance("assert 1 + 1 == 2", "❌ REJECTED"), "REJECTED"),
        ("**Overall Status:** ✅ APPROVED", "REJECTED"),  # Nothing was run
    ],
)
async def test_a_product_is_accepted_only_if_its_checks_pass(
    answer: str, status: str, tmp_path: Path
) -> None:
    root = Workspace.create(tmp_path).root

    result = await make(ProductValidatorAgent, root)._parse_output(reply(answer), STATE)

    assert result["acceptance_status"] == status
    assert f"**{status}**" in (root / "ACCEPTANCE_REPORT.md").read_text("utf-8")


async def test_a_metric_that_is_not_given_is_unknown(tmp_path: Path) -> None:
    root = Workspace.create(tmp_path).root
    result = await make(ProductValidatorAgent, root)._parse_output(
        reply(acceptance("assert True")), STATE
    )
    assert result["functional_requirements_met"] == "4/5"
    assert result["acceptance_criteria_met"] == "Unknown"


async def test_the_product_check_gets_an_overview_of_the_code(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/slug.py").write_text(
        "class Slug:\n    pass\n\n\ndef make(): ...\n"
    )
    (tmp_path / "src/data.py").write_bytes(b"\xff\xfe")
    (tmp_path / "tests/test_slug.py").write_text(
        "def test_a(): ...\ndef test_b(): ...\n"
    )
    (tmp_path / "tests/test_data.py").write_bytes(b"\xff\xfe")

    prompt = await make(ProductValidatorAgent, tmp_path)._build_prompt(STATE)

    for text in (
        "Classes: Slug",
        "Functions: make",
        "**test_slug.py** (2 tests)",
        "**data.py** (unreadable)",
        "**test_data.py** (unreadable)",
    ):
        assert text in prompt


@pytest.mark.parametrize("agent", [SecurityValidatorAgent, ProductValidatorAgent])
async def test_the_reviewers_read_the_page_too(
    agent: type[SecurityValidatorAgent | ProductValidatorAgent], tmp_path: Path
) -> None:
    static = tmp_path / "src/calc/static"
    static.mkdir(parents=True)
    (static / "app.js").write_text("out.innerHTML = answer;")
    (static / "logo.png").write_bytes(b"\x89PNG")

    prompt = await make(agent, tmp_path)._build_prompt(STATE)

    assert "```js\nout.innerHTML = answer;" in prompt
    assert "logo.png" not in prompt
