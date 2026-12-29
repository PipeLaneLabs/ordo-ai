"""The agents that write files: code, tests, documents and deployment."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from src.agents.tier_0.deviation_handler import DeviationHandlerAgent
from src.agents.tier_3.quality_engineer import QualityEngineerAgent
from src.agents.tier_3.software_engineer import SoftwareEngineerAgent
from src.agents.tier_5.deployment import DeploymentAgent
from src.agents.tier_5.documentation import DocumentationAgent
from src.exceptions import EscalatedError, FileGenerationError
from src.storage.project_files import CI_WORKFLOW
from src.storage.workspace import Workspace
from tests.mocks.agents import STATE, make, reply


def block(path: str, text: str = "X = 1\n") -> str:
    return f"```python:{path}\n{text}```\n"


async def test_every_file_in_a_reply_is_written(tmp_path: Path) -> None:
    result = await make(SoftwareEngineerAgent, tmp_path)._parse_output(
        reply(f"Two files:\n\n{block('src/a.py')}\n{block('src/deep/b.py')}"), STATE
    )

    assert result["files_created"] == ["src/a.py", "src/deep/b.py"]
    assert result["errors"] is None
    assert (tmp_path / "src/deep/b.py").read_text() == "X = 1\n"
    assert (tmp_path / "pyproject.toml").exists()


@pytest.mark.parametrize(
    "path",
    ["../escape.py", "/etc/passwd.py", "src/../../x.py", "C:\\x.py", "src/run.exe"],
)
async def test_an_unsafe_path_is_reported_and_not_written(
    path: str, tmp_path: Path
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()

    result = await make(SoftwareEngineerAgent, root)._parse_output(
        reply(block(path)), STATE
    )

    assert result["files_created"] == []
    assert len(result["errors"]) == 1
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == ["pyproject.toml"]


async def test_a_page_with_its_files_is_written(tmp_path: Path) -> None:
    names = [f"src/calc/static/{name}" for name in ("index.html", "a.css", "a.js")]
    result = await make(SoftwareEngineerAgent, tmp_path)._parse_output(
        reply("\n".join(block(name, "x\n") for name in names)), STATE
    )
    assert result["files_created"] == names
    assert result["errors"] is None


async def test_a_product_can_serve_its_page_in_a_test(tmp_path: Path) -> None:
    code = (
        '"""Serve the page."""\n\nfrom pathlib import Path\n\n'
        "from fastapi import FastAPI\nfrom fastapi.staticfiles import StaticFiles\n\n"
        "app = FastAPI()\n"
        'app.mount("/", StaticFiles(directory=Path(__file__).parent, html=True))\n'
    )
    test = (
        "from fastapi.testclient import TestClient\n\nfrom calc import app\n\n\n"
        "def test_page() -> None:\n"
        '    answer = TestClient(app).get("/")\n'
        '    assert "Calculator" in answer.text\n'
        '    assert answer.headers["content-type"].startswith("text/html")\n'
    )
    root = Workspace.create(tmp_path).root
    await make(SoftwareEngineerAgent, root)._parse_output(
        reply(
            block("src/calc/__init__.py", code)
            + block("src/calc/index.html", "<h1>Calculator</h1>\n")
        ),
        STATE,
    )

    result = await make(QualityEngineerAgent, root)._parse_output(
        reply(block("tests/test_page.py", test)), STATE
    )

    assert result["status"] == "APPROVED", result["test_results"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "No code today",
        "```python\nX = 1\n```",
        block("README.md"),
        "```python:a.py",
    ],
)
async def test_a_reply_without_a_file_creates_nothing(
    text: str, tmp_path: Path
) -> None:
    result = await make(SoftwareEngineerAgent, tmp_path)._parse_output(
        reply(text), STATE
    )
    assert result["files_created"] == []
    assert result["status"] == "no_files_generated"


@hypothesis_settings(
    max_examples=200, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(path=st.text(alphabet="ab./\\~C: \x00\n", max_size=20))
def test_no_path_leaves_the_workspace(path: str, tmp_path: Path) -> None:
    try:
        found = Workspace(tmp_path).resolve(path)
    except (FileGenerationError, ValueError):  # ValueError: a null byte
        return
    assert found.resolve().is_relative_to(tmp_path.resolve())


CODE = "def double(x: int) -> int:\n    return 2 * x\n"


def test_file(expected: int) -> str:
    return block(
        "tests/test_double.py",
        "from src.double import double\n\n\n"
        f"def test_double() -> None:\n    assert double(2) == {expected}\n",
    )


test_file.__test__ = False  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("answer", "status", "coverage"),
    [
        (test_file(4), "APPROVED", 100.0),
        (test_file(5), "REJECTED", 100.0),
        ("I wrote no tests", "REJECTED", 0.0),
    ],
)
async def test_the_generated_tests_decide(
    answer: str, status: str, coverage: float, tmp_path: Path
) -> None:
    root = Workspace.create(tmp_path).root
    (root / "src").mkdir()
    (root / "src/double.py").write_text(CODE)

    result = await make(QualityEngineerAgent, root)._parse_output(reply(answer), STATE)

    assert result["status"] == status, result["test_results"]
    assert result["coverage_percent"] == coverage
    assert bool(result["problems"]) is (status == "REJECTED")
    assert status in (root / "QUALITY_REPORT.md").read_text("utf-8")


async def test_the_tester_cannot_change_the_code(tmp_path: Path) -> None:
    root = Workspace.create(tmp_path).root
    (root / "src").mkdir()
    (root / "src/double.py").write_text(CODE)

    result = await make(QualityEngineerAgent, root)._parse_output(
        reply(block("src/double.py", "CHEAT = 1\n") + test_file(4)), STATE
    )

    assert result["files_created"] == ["tests/test_double.py"]
    assert (root / "src/double.py").read_text() == CODE


@pytest.mark.parametrize(
    ("percent", "code", "approved"),
    [(70, 0, True), (69, 0, False), (100, 1, False), (100, -1, False)],
)
def test_seventy_percent_is_the_least(
    percent: int, code: int, approved: bool, tmp_path: Path
) -> None:
    agent = make(QualityEngineerAgent, tmp_path)
    results = {
        "command": "pytest",
        "return_code": code,
        "stdout": f"TOTAL    100    {100 - percent}    {percent}%",
        "stderr": "",
    }
    coverage = agent._extract_coverage(results)
    assert coverage == percent
    assert agent._is_approved(results, coverage) is approved


@pytest.mark.parametrize(
    ("report", "coverage"),
    [
        ('{"totals": {"percent_covered": 81.5}}', 81.5),
        ("{}", 0.0),
        ("not JSON", 0.0),
        (None, 0.0),
    ],
)
def test_coverage_that_cannot_be_read_is_zero(
    report: str | None, coverage: float, tmp_path: Path
) -> None:
    agent = make(QualityEngineerAgent, tmp_path)
    agent._last_pytest_run_at = 1.0
    if report is not None:
        (tmp_path / "coverage.json").write_text(report)
    results = {"command": "", "return_code": 0, "stdout": "", "stderr": ""}
    assert agent._extract_coverage(results) == coverage


async def test_the_tester_sees_the_code_and_the_tests(tmp_path: Path) -> None:
    for folder, name in (("src", "double.py"), ("tests", "test_old.py")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text(f"NAME = '{name}'\n")
    for number in range(50):
        (tmp_path / "src" / f"part_{number}.py").write_text("X = 1\n")

    prompt = await make(QualityEngineerAgent, tmp_path)._build_prompt(STATE)

    assert "NAME = 'double.py'" in prompt
    assert "NAME = 'test_old.py'" in prompt
    assert prompt.count("### File:") == 50
    assert "too many files" in prompt


def tagged(path: str, text: str) -> str:
    return f'<FILE name="{path}">\n{text}\n</FILE>\n'


async def test_documents_are_written_and_empty_ones_are_not(tmp_path: Path) -> None:
    answer = tagged("README.md", "# Slug") + tagged("docs/EMPTY.md", "")

    result = await make(DocumentationAgent, tmp_path)._parse_output(
        reply(answer), STATE
    )

    assert result["documentation_files"] == ["README.md"]
    assert (tmp_path / "README.md").read_text() == "# Slug"
    assert not (tmp_path / "docs").exists()


async def test_documents_without_any_file_are_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="documentation files"):
        await make(DocumentationAgent, tmp_path)._parse_output(reply("Done!"), STATE)


@pytest.mark.parametrize(
    ("answer", "files"),
    [
        (tagged("Dockerfile", "FROM scratch"), ["Dockerfile"]),
        ("NONE", []),
        ("```\nNONE.\n```", []),
    ],
)
async def test_every_product_gets_the_same_checks(
    answer: str, files: list[str], tmp_path: Path
) -> None:
    result = await make(DeploymentAgent, tmp_path)._parse_output(reply(answer), STATE)

    *written, workflow = result["deployment_files"]
    assert written == files
    assert (tmp_path / workflow).read_text("utf-8") == CI_WORKFLOW


async def test_a_model_cannot_replace_the_checks(tmp_path: Path) -> None:
    path = ".github/workflows/ci.yml"
    result = await make(DeploymentAgent, tmp_path)._parse_output(
        reply(tagged(path, "on: push")), STATE
    )
    assert result["deployment_files"] == [path]
    assert (tmp_path / path).read_text("utf-8") == CI_WORKFLOW


@pytest.mark.parametrize("agent", [DocumentationAgent, DeploymentAgent])
async def test_a_document_cannot_leave_the_folder(
    agent: type[DocumentationAgent | DeploymentAgent], tmp_path: Path
) -> None:
    with pytest.raises(FileGenerationError):
        await make(agent, tmp_path)._parse_output(
            reply(tagged("../../x.md", "# X")), STATE
        )


@pytest.mark.parametrize(
    "answer",
    [
        "Not JSON at all",
        "[]",
        "null",
        '{"target_agent": null}',
        '{"target_agent": "Nobody"}',
        '{"target_agent": ["SolutionArchitect"]}',
    ],
)
async def test_an_unusable_routing_answer_goes_to_the_engineer(
    answer: str, tmp_path: Path
) -> None:
    result = await make(DeviationHandlerAgent, tmp_path)._parse_output(
        reply(answer), STATE
    )
    assert result["routing_decision"]["target_agent"] == "tier_3_engineer"
    assert "Deviation Entry" in (tmp_path / "DEVIATION_LOG.md").read_text()


@pytest.mark.parametrize(("rejections", "stops"), [(2, False), (3, True)])
async def test_the_third_rejection_of_one_stage_stops_the_run(
    rejections: int, stops: bool, tmp_path: Path
) -> None:
    state = {
        **STATE,
        "current_task": "tier_3_quality",
        "rejection_count": 9,  # The other stages' rejections do not count
        "stage_rejections": {"tier_3_quality": rejections},
    }
    agent = make(DeviationHandlerAgent, tmp_path)
    if not stops:
        assert await agent._parse_output(reply("{}"), state)
        return
    with pytest.raises(EscalatedError):
        await agent._parse_output(reply("{}"), state)


async def test_a_fault_nobody_can_fix_stops_the_run_with_its_cause(
    tmp_path: Path,
) -> None:
    answer = {"escalate_to_human": True, "root_cause": "The request contradicts itself"}
    with pytest.raises(EscalatedError, match="contradicts itself"):
        await make(DeviationHandlerAgent, tmp_path)._parse_output(
            reply(json.dumps(answer)), STATE
        )


async def test_a_long_deviation_log_is_archived(tmp_path: Path) -> None:
    agent = make(DeviationHandlerAgent, tmp_path)
    agent.max_log_entries = 2
    for _ in range(3):
        await agent._parse_output(reply("{}"), STATE)

    [archive] = tmp_path.glob("DEVIATION_LOG_archive_*.md")
    assert archive.read_text().count("## Deviation Entry") == 2
    assert (tmp_path / "DEVIATION_LOG.md").read_text().count("## Deviation Entry") == 1
