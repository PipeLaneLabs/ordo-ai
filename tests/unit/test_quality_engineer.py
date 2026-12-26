"""Unit tests for QualityEngineerAgent.

Tests the Quality Engineer Agent's test generation, execution,
and coverage analysis capabilities.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agents.tier_3.quality_engineer import QualityEngineerAgent
from src.config import Settings
from src.llm.base_client import LLMResponse
from src.storage.workspace import Workspace


@pytest.fixture
def mock_llm_client():
    """Mock LLM client for testing."""
    client = AsyncMock()
    client.generate = AsyncMock(
        return_value=LLMResponse(
            content="```python:tests/unit/test_example.py\ndef test_example():\n    assert True\n```",
            model="deepseek/deepseek-chat",
            tokens_used=100,
            tokens_prompt=60,
            tokens_completion=40,
            cost_usd=0.0001,
            latency_ms=500,
            provider="openrouter",
            finish_reason="stop",
        )
    )
    return client


@pytest.fixture
def mock_budget_guard():
    """Mock budget guard for testing."""
    guard = MagicMock()
    guard.reserve_budget = MagicMock()
    guard.record_usage = MagicMock()
    return guard


@pytest.fixture
def mock_settings() -> Settings:
    """Mock settings for testing."""
    return Settings(
        openrouter_api_key="sk-fake-key-for-testing",
        google_api_key="fake-google-key",
        jwt_secret_key="test-secret-key-min-32-chars-long-123456",
        postgres_password="test_password_123",
        minio_secret_key="fake-minio-key",
    )


@pytest.fixture
def quality_engineer(mock_llm_client, mock_budget_guard, mock_settings):
    """Create QualityEngineerAgent instance for testing."""
    return QualityEngineerAgent(
        name="QualityEngineerAgent",
        llm_client=mock_llm_client,
        budget_guard=mock_budget_guard,
        settings=mock_settings,
        token_budget=12000,
    )


def test_initialization(quality_engineer):
    """Test QualityEngineerAgent initializes correctly."""
    assert quality_engineer.name == "QualityEngineerAgent"
    assert quality_engineer.token_budget == 12000


def test_get_temperature(quality_engineer):
    """Test temperature is 0.3 for balanced creativity."""
    assert quality_engineer._get_temperature() == 0.3


def test_extract_coverage_from_output(quality_engineer):
    """Test coverage percentage extraction from pytest output."""
    results = {
        "stdout": "TOTAL    1234    567    75%",
        "stderr": "",
    }

    coverage = quality_engineer._extract_coverage(results)
    assert coverage == 75.0


def test_extract_coverage_no_match(quality_engineer):
    """Test coverage extraction when no match found."""
    results = {
        "stdout": "No coverage info here",
        "stderr": "",
    }

    coverage = quality_engineer._extract_coverage(results)
    assert coverage == 0.0


def test_is_approved_passing_tests_good_coverage(quality_engineer):
    """Test approval when tests pass and coverage >= 70%."""
    results = {"return_code": 0}
    coverage = 75.0

    assert quality_engineer._is_approved(results, coverage) is True


def test_is_approved_failing_tests(quality_engineer):
    """Test rejection when tests fail."""
    results = {"return_code": 1}
    coverage = 75.0

    assert quality_engineer._is_approved(results, coverage) is False


def test_is_approved_low_coverage(quality_engineer):
    """Test rejection when coverage < 70%."""
    results = {"return_code": 0}
    coverage = 65.0

    assert quality_engineer._is_approved(results, coverage) is False


def test_is_approved_exact_threshold(quality_engineer):
    """Test approval at exactly 70% coverage."""
    results = {"return_code": 0}
    coverage = 70.0

    assert quality_engineer._is_approved(results, coverage) is True


def test_generate_quality_report_passing(quality_engineer):
    """Test quality report generation for passing tests."""
    results = {"return_code": 0, "stdout": "All tests passed", "stderr": ""}
    new_tests = ["tests/unit/test_a.py", "tests/unit/test_b.py"]
    coverage = 85.0

    report = quality_engineer._generate_quality_report(results, new_tests, coverage)

    assert "✅ PASSED" in report
    assert "85.0%" in report
    assert "test_a.py" in report
    assert "test_b.py" in report
    assert "✅ APPROVED" in report


def test_generate_quality_report_failing(quality_engineer):
    """Test quality report generation for failing tests."""
    results = {"return_code": 1, "stdout": "Tests failed", "stderr": "Error"}
    new_tests = ["tests/unit/test_a.py"]
    coverage = 65.0

    report = quality_engineer._generate_quality_report(results, new_tests, coverage)

    assert "❌ FAILED" in report
    assert "65.0%" in report
    assert "❌ REJECTED" in report


@pytest.mark.asyncio
async def test_parse_output_extracts_test_files(quality_engineer):
    """Test extraction of test files from LLM response."""
    response = LLMResponse(
        content="""```python:tests/unit/test_a.py
def test_a():
    assert True
```

```python:tests/unit/test_b.py
def test_b():
    assert True
```""",
        model="deepseek/deepseek-chat",
        tokens_used=200,
        tokens_prompt=120,
        tokens_completion=80,
        cost_usd=0.0002,
        latency_ms=500,
        provider="openrouter",
        finish_reason="stop",
    )

    with (
        patch.object(quality_engineer, "_write_file", new=AsyncMock()),
        patch.object(
            quality_engineer,
            "_run_pytest",
            new=AsyncMock(
                return_value={
                    "return_code": 0,
                    "stdout": "TOTAL 100 0 100%",
                    "stderr": "",
                }
            ),
        ),
    ):
        result = await quality_engineer._parse_output(response, {})

        assert len(result["files_created"]) == 2
        assert "tests/unit/test_a.py" in result["files_created"]
        assert "tests/unit/test_b.py" in result["files_created"]


@pytest.mark.asyncio
async def test_parse_output_ignores_non_test_files(quality_engineer):
    """Test that non-test files are ignored."""
    response = LLMResponse(
        content="""```python:src/main.py
print("not a test")
```

```python:tests/unit/test_a.py
def test_a():
    assert True
```""",
        model="deepseek/deepseek-chat",
        tokens_used=200,
        tokens_prompt=120,
        tokens_completion=80,
        cost_usd=0.0002,
        latency_ms=500,
        provider="openrouter",
        finish_reason="stop",
    )

    with (
        patch.object(quality_engineer, "_write_file", new=AsyncMock()),
        patch.object(
            quality_engineer,
            "_run_pytest",
            new=AsyncMock(
                return_value={
                    "return_code": 0,
                    "stdout": "TOTAL 100 0 100%",
                    "stderr": "",
                }
            ),
        ),
    ):
        result = await quality_engineer._parse_output(response, {})

        assert len(result["files_created"]) == 1
        assert "tests/unit/test_a.py" in result["files_created"]
        assert "src/main.py" not in result["files_created"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("expected", "passes"), [(2, True), (3, False)])
async def test_run_pytest_reports_the_real_outcome(
    quality_engineer, tmp_path, expected, passes
):
    """The generated tests really run, with coverage of the generated code."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calc.py").write_text("def two():\n    return 2\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text(
        f"from src.calc import two\n\ndef test_two():\n    assert two() == {expected}\n"
    )
    quality_engineer.workspace = Workspace.create(tmp_path)

    result = await quality_engineer._run_pytest()

    assert (result["return_code"] == 0) is passes
    assert quality_engineer._extract_coverage(result) == 100.0


@pytest.mark.asyncio
async def test_run_pytest_ignores_an_installed_src_package(quality_engineer, tmp_path):
    """`poetry install` makes this project's own ``src`` importable by the tools.

    Python prefers it to a generated ``src`` without ``__init__.py``.
    """
    installed = tmp_path / "installed"
    (installed / "src").mkdir(parents=True)
    (installed / "src" / "__init__.py").touch()
    root = tmp_path / "workspace"
    (root / "src").mkdir(parents=True)
    (root / "src" / "calc.py").write_text("def two():\n    return 2\n")
    (root / "tests").mkdir()
    (root / "tests" / "test_calc.py").write_text(
        "from src.calc import two\n\ndef test_two():\n    assert two() == 2\n"
    )
    (root / "pyproject.toml").write_text(
        f"[tool.pytest.ini_options]\npythonpath = ['.', '{installed.as_posix()}']\n"
    )
    quality_engineer.workspace = Workspace.create(root)

    result = await quality_engineer._run_pytest()

    assert result["return_code"] == 0, result["stdout"]
    assert quality_engineer._extract_coverage(result) == 100.0


@pytest.mark.asyncio
async def test_build_prompt_includes_requirements(quality_engineer):
    """Test prompt includes REQUIREMENTS.md content."""
    state = {"current_phase": "development"}

    with (
        patch.object(
            quality_engineer,
            "_read_if_exists",
            new=AsyncMock(return_value="Requirements content"),
        ),
        patch.object(
            quality_engineer, "_read_src_files", new=AsyncMock(return_value="")
        ),
        patch.object(
            quality_engineer, "_read_existing_tests", new=AsyncMock(return_value="")
        ),
    ):
        prompt = await quality_engineer._build_prompt(state)

        assert "Requirements content" in prompt or "REQUIREMENTS.md" in prompt
