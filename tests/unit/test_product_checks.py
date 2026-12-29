"""What runs decides whether a product is accepted, not what a model says about it."""

import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src.agents.tier_3.software_engineer import SoftwareEngineerAgent
from src.agents.tier_3.static_analysis import StaticAnalysisAgent
from src.agents.tier_4.product_validator import ProductValidatorAgent
from src.agents.tier_5.deployment import DeploymentAgent
from src.agents.tier_5.documentation import DocumentationAgent
from src.storage.project_files import CI_WORKFLOW, pyproject
from src.storage.workspace import Workspace
from tests.mocks.agents import STATE, make, reply

HALVES = (
    '"""Halves."""\n\n\ndef halve(n: int) -> tuple[int, int]:\n'
    '    """Split n in two."""\n    return n // 2, n {}\n'
)
CHECKS = (
    "```python:tests/acceptance/test_acceptance.py\nfrom halves import halve\n\n\n"
    "def test_the_parts_add_up() -> None:\n    assert sum(halve(7)) == 7\n```\n\n"
)


@pytest.fixture
def product(tmp_path: Path) -> Path:
    """Return a workspace with a package whose halves add up."""
    (tmp_path / "src" / "halves").mkdir(parents=True)
    (tmp_path / "src/halves/__init__.py").write_text(HALVES.format("- n // 2"))
    return Workspace.create(tmp_path).root


async def test_a_product_that_fails_its_acceptance_check_is_rejected(
    product: Path,
) -> None:
    agent = make(ProductValidatorAgent, product)
    approving = reply(f"{CHECKS}# Report\n\n**Overall Status:** APPROVED\n")

    good = await agent._parse_output(approving, STATE)
    (product / "src/halves/__init__.py").write_text(HALVES.format("// 2"))
    bad = await agent._parse_output(approving, STATE)

    assert good["acceptance_status"] == "APPROVED"
    assert bad["acceptance_status"] == "REJECTED"
    assert "test_the_parts_add_up" in bad["acceptance_problems"][0]
    assert "REJECTED" in (product / "ACCEPTANCE_REPORT.md").read_text()


async def test_approval_without_checks_is_a_rejection(product: Path) -> None:
    result = await make(ProductValidatorAgent, product)._parse_output(
        reply("# Report\n\n**Overall Status:** APPROVED\n"), STATE
    )

    assert result["acceptance_status"] == "REJECTED"


@pytest.mark.parametrize(("module", "fails"), [("halves", False), ("wrong", True)])
async def test_examples_in_the_readme_must_run(
    module: str, fails: bool, product: Path
) -> None:
    readme = (
        f"# Halves\n\n```python\nfrom {module} import halve\n```\n\nThen:\n\n"
        "```python\nprint(halve(7))\n```\n"
    )

    result = await make(DocumentationAgent, product)._parse_output(
        reply(f'<FILE name="README.md">\n{readme}</FILE>'), STATE
    )

    assert bool(result["example_problems"]) is fails


async def test_a_listed_signature_is_not_run_as_an_example(product: Path) -> None:
    signature = "```python\ndef halve(n: int) -> tuple[int, int]\n```"
    example = "```python\nfrom halves import halve\n\nprint(halve(7))\n```"

    result = await make(DocumentationAgent, product)._parse_output(
        reply(f'<FILE name="README.md">\n{signature}\n\n{example}\n</FILE>'), STATE
    )

    assert result["example_problems"] == []


async def test_the_readme_installs_only_files_that_exist(product: Path) -> None:
    result = await make(DocumentationAgent, product)._parse_output(
        reply('<FILE name="README.md">\npip install -r dev.txt\n</FILE>'), STATE
    )

    assert result["example_problems"] == [
        "README.md installs dev.txt, which does not exist"
    ]


async def test_a_library_gets_only_the_shared_workflow(product: Path) -> None:
    result = await make(DeploymentAgent, product)._parse_output(reply("`NONE`"), STATE)

    assert result["deployment_files"] == [".github/workflows/ci.yml"]
    assert (product / ".github/workflows/ci.yml").read_text() == CI_WORKFLOW


async def test_the_engineer_cannot_weaken_the_checks(tmp_path: Path) -> None:
    proposed = (
        '[project]\nname = "halves"\ndependencies = ["httpx>=0.28", "not valid!"]\n'
        '[project.scripts]\nhalves = "halves.__main__:main"\n'
        "[tool.mypy]\nignore_errors = true\n"
    )

    await make(SoftwareEngineerAgent, tmp_path)._parse_output(
        reply(
            f"```toml:pyproject.toml\n{proposed}```\n\n"
            f"```python:src/halves/__init__.py\n{HALVES.format('- n // 2')}```\n"
        ),
        STATE,
    )

    config = tomllib.loads((tmp_path / "pyproject.toml").read_text())
    assert config["project"]["name"] == "halves"
    assert config["project"]["dependencies"] == ["httpx>=0.28"]
    assert config["project"]["scripts"] == {"halves": "halves.__main__:main"}
    assert "ignore_errors" not in config["tool"]["mypy"]
    assert config["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == [
        "src/halves"
    ]


@pytest.mark.parametrize("proposed", ["not toml [", "project = 1", ""])
def test_a_broken_configuration_falls_back(proposed: str, product: Path) -> None:
    assert tomllib.loads(pyproject(product, proposed))["project"]["name"] == "halves"


@pytest.mark.parametrize(
    ("complexity", "status"),
    [
        ("src/a.py\n    F 1:0 f - B\n", "APPROVED"),
        ("src/a.py\n    F 1:0 f - C\n", "REJECTED"),
        ("src/a.py\n    C 1:0 A - C\n", "APPROVED"),
    ],
)
async def test_the_tools_decide_whatever_the_model_says(
    complexity: str, status: str, tmp_path: Path
) -> None:
    clean = {"command": "", "return_code": 0, "stdout": "", "stderr": ""}
    state = {
        **STATE,
        "tool_results": {"mypy": clean, "radon": {**clean, "stdout": complexity}},
    }

    for opinion in ("APPROVED", "REJECTED"):
        result = await make(StaticAnalysisAgent, tmp_path)._parse_output(
            reply(f'```json\n{{"status": "{opinion}"}}\n```'), state
        )
        assert result["status"] == status


VALUES = st.recursive(
    st.text() | st.integers() | st.none() | st.booleans(),
    lambda inner: st.lists(inner, max_size=3)
    | st.dictionaries(st.text(), inner, max_size=3),
    max_leaves=6,
)


@given(
    project=st.fixed_dictionaries(
        {},
        optional=dict.fromkeys(
            ("name", "description", "dependencies", "scripts"), VALUES
        ),
    )
)
def test_whatever_the_engineer_proposes_the_configuration_is_valid(
    project: dict[str, object],
) -> None:
    with patch("src.storage.project_files._project_table", return_value=project):
        config = tomllib.loads(pyproject(Path("nowhere")))
    assert config["project"]["name"]
    assert config["tool"]["mypy"]["disallow_untyped_defs"] is True
