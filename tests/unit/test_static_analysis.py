"""Unit tests for StaticAnalysisAgent.

Tests the Static Analysis Agent's tool execution, report generation,
and quality checking capabilities.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agents.tier_3.static_analysis import StaticAnalysisAgent
from src.config import Settings
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState, create_initial_state


@pytest.fixture
def mock_llm_client():
    """Mock LLM client for testing."""
    client = AsyncMock()
    client.generate = AsyncMock(
        return_value=LLMResponse(
            content="""```markdown:COMPLIANCE_LOG.md
# Code Compliance Log
Status: APPROVED
```

```json
{"status": "APPROVED", "critical_issues_count": 0}
```""",
            model="google/gemini-2.0-flash-exp:free",
            tokens_used=100,
            tokens_prompt=60,
            tokens_completion=40,
            cost_usd=0.0001,
            latency_ms=300,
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
def mock_settings():
    """Mock settings for testing."""
    return Settings(
        environment="test",
        log_level="DEBUG",
        postgres_host="localhost",
        postgres_port=5432,
        postgres_db="test",
        postgres_user="test",
        postgres_password="test-pass-123",
        redis_host="localhost",
        redis_port=6379,
        redis_db=0,
        minio_endpoint="localhost:9000",
        minio_secret_key="minio-secret-123",
        openrouter_api_key="test-api-key-12345",
        google_api_key="test-api-key-12345",
        jwt_secret_key="test-secret-key-min-32-chars-long-123456",
        human_approval_timeout=300,
        total_budget_tokens=100000,
        max_monthly_budget_usd=10.0,
    )


@pytest.fixture
def static_analysis(mock_llm_client, mock_budget_guard, mock_settings):
    """Create StaticAnalysisAgent instance for testing."""
    return StaticAnalysisAgent(
        name="StaticAnalysisAgent",
        llm_client=mock_llm_client,
        budget_guard=mock_budget_guard,
        settings=mock_settings,
        token_budget=2000,
    )


def test_initialization(static_analysis):
    """Test StaticAnalysisAgent initializes correctly."""
    assert static_analysis.name == "StaticAnalysisAgent"
    assert static_analysis.token_budget == 2000


def test_get_temperature(static_analysis):
    """Test temperature is 0.1 for determinism."""
    assert static_analysis._get_temperature() == 0.1


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["black", "ruff", "mypy"])
async def test_failed_tool_overrules_an_approving_model(static_analysis, tool):
    """A tool that failed, or never ran (-1), blocks whatever the model says."""
    response = LLMResponse(
        content='```json\n{"status": "APPROVED"}\n```',
        model="test-model",
        tokens_used=1,
        tokens_prompt=1,
        tokens_completion=0,
        cost_usd=0.0,
        latency_ms=1,
        provider="openrouter",
        finish_reason="stop",
    )
    state = create_initial_state("wf-1", "Static analysis", "trace-1")
    state["tool_results"] = {
        tool: {"command": tool, "return_code": -1, "stdout": "", "stderr": "missing"}
    }

    result = await static_analysis._parse_output(response, state)

    assert result["status"] == "REJECTED"
    assert result["critical_issues"] == [f"{tool}: missing"]


@pytest.mark.asyncio
async def test_parse_output_extracts_compliance_log(static_analysis):
    """Test COMPLIANCE_LOG.md extraction."""
    response = LLMResponse(
        content="""```markdown:COMPLIANCE_LOG.md
# Code Compliance Log
Status: APPROVED
```""",
        model="google/gemini-2.0-flash-exp:free",
        tokens_used=100,
        tokens_prompt=60,
        tokens_completion=40,
        cost_usd=0.0001,
        latency_ms=300,
        provider="openrouter",
        finish_reason="stop",
    )
    state = create_initial_state("wf-1", "Static analysis", "trace-1")

    with patch.object(static_analysis, "_write_file", new=AsyncMock()):
        result = await static_analysis._parse_output(response, state)

        assert result["report_generated"] is True


@pytest.mark.asyncio
async def test_parse_output_extracts_json_summary(static_analysis):
    """Test JSON summary extraction."""
    response = LLMResponse(
        content="""```json
{"status": "APPROVED", "critical_issues_count": 0}
```""",
        model="google/gemini-2.0-flash-exp:free",
        tokens_used=100,
        tokens_prompt=60,
        tokens_completion=40,
        cost_usd=0.0001,
        latency_ms=300,
        provider="openrouter",
        finish_reason="stop",
    )
    state = create_initial_state("wf-1", "Static analysis", "trace-1")

    result = await static_analysis._parse_output(response, state)

    assert result["status"] == "APPROVED"
    assert result["critical_issues_count"] == 0


@pytest.mark.asyncio
async def test_parse_output_fallback_markdown(static_analysis):
    """Test fallback markdown parsing without filename."""
    response = LLMResponse(
        content="""```markdown
# Code Compliance Log
```""",
        model="google/gemini-2.0-flash-exp:free",
        tokens_used=100,
        tokens_prompt=60,
        tokens_completion=40,
        cost_usd=0.0001,
        latency_ms=300,
        provider="openrouter",
        finish_reason="stop",
    )
    state = create_initial_state("wf-1", "Static analysis", "trace-1")

    with patch.object(static_analysis, "_write_file", new=AsyncMock()):
        result = await static_analysis._parse_output(response, state)

        assert result["report_generated"] is True


@pytest.mark.asyncio
async def test_parse_output_invalid_json(static_analysis):
    """Test handling of invalid JSON."""
    response = LLMResponse(
        content="""```json
{invalid json}
```""",
        model="google/gemini-2.0-flash-exp:free",
        tokens_used=100,
        tokens_prompt=60,
        tokens_completion=40,
        cost_usd=0.0001,
        latency_ms=300,
        provider="openrouter",
        finish_reason="stop",
    )
    state = create_initial_state("wf-1", "Static analysis", "trace-1")

    result = await static_analysis._parse_output(response, state)

    assert result["status"] == "ERROR"
    assert "error" in result


@pytest.mark.asyncio
async def test_parse_output_without_verdict_is_not_approved(static_analysis):
    """A reply without a verdict must not pass the gate."""
    response = LLMResponse(
        content="No JSON here",
        model="google/gemini-2.0-flash-exp:free",
        tokens_used=50,
        tokens_prompt=30,
        tokens_completion=20,
        cost_usd=0.00005,
        latency_ms=300,
        provider="openrouter",
        finish_reason="stop",
    )
    state = create_initial_state("wf-1", "Static analysis", "trace-1")

    result = await static_analysis._parse_output(response, state)

    assert result["status"] == "ERROR"


@pytest.mark.asyncio
async def test_build_prompt_includes_tool_results(static_analysis):
    """Test prompt includes all tool outputs."""
    state: WorkflowState = create_initial_state("wf-1", "Static analysis", "trace-1")
    tool_results = {
        "black": {"command": "black --check", "return_code": 0, "stdout": "All done!"},
        "ruff": {"command": "ruff check", "return_code": 0, "stdout": ""},
        "mypy": {"command": "mypy", "return_code": 0, "stdout": "Success"},
        "radon": {"command": "radon cc", "return_code": 0, "stdout": "B"},
    }

    with patch.object(
        static_analysis, "_read_if_exists", new=AsyncMock(return_value="")
    ):
        prompt = await static_analysis._build_prompt(
            state, **{"tool_results": tool_results}
        )

        assert "Black (Code Formatting)" in prompt
        assert "Ruff (Linting)" in prompt
        assert "Mypy (Type Checking)" in prompt
        assert "Radon (Complexity Analysis)" in prompt
