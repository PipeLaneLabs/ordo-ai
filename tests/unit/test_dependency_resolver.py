"""Unit tests for DependencyResolverAgent."""

from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agents.tier_2.dependency_resolver import DependencyResolverAgent
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState, create_initial_state


@pytest.fixture
def mock_llm_client():
    client = MagicMock()
    client.generate = AsyncMock()
    return client


@pytest.fixture
def mock_budget_guard():
    guard = MagicMock()
    guard.reserve_budget = MagicMock()
    guard.record_usage = MagicMock()
    return guard


@pytest.fixture
def mock_settings():
    return MagicMock()


@pytest.fixture
def agent(mock_llm_client, mock_budget_guard, mock_settings):
    agent = DependencyResolverAgent(
        llm_client=mock_llm_client,
        budget_guard=mock_budget_guard,
        settings=mock_settings,
    )
    agent_any = cast(Any, agent)
    agent_any._read_if_exists = AsyncMock()
    agent_any._write_file = AsyncMock()
    return agent


@pytest.fixture
def workflow_state() -> WorkflowState:
    state = create_initial_state("wf-123", "Resolve dependencies", "trace-123")
    state["budget_remaining_tokens"] = 5000
    state["budget_remaining_usd"] = 1.0
    state["budget_used_tokens"] = 0
    state["budget_used_usd"] = 0.0
    return state


@pytest.mark.anyio
async def test_build_prompt_success(agent, workflow_state):
    agent._read_if_exists.side_effect = ["Tasks content", "Architecture content"]

    prompt = await agent._build_prompt(workflow_state)

    assert "Tasks Document" in prompt
    assert "Architecture Document" in prompt


@pytest.mark.anyio
async def test_build_prompt_missing_tasks(agent, workflow_state):
    agent._read_if_exists.side_effect = [None, "Architecture"]

    with pytest.raises(ValueError, match=r"TASKS\.md not found"):
        await agent._build_prompt(workflow_state)


@pytest.mark.anyio
async def test_parse_output_success_secure(agent, workflow_state):
    mock_response = MagicMock()
    mock_response.content = """# Dependency Management

## Production Dependencies
- package==1.0.0

## Security Scan Results
Critical Issues: 0

## License Compatibility
✅ NONE FOUND
"""
    mock_response.tokens_used = 100

    result = await agent._parse_output(mock_response, workflow_state)

    assert result["dependencies_generated"] is True
    assert result["has_security_issues"] is False
    assert result["has_license_issues"] is False
    agent._write_file.assert_called_once_with(
        "DEPENDENCIES.md", mock_response.content.strip()
    )


@pytest.mark.anyio
async def test_parse_output_with_security_issues(agent, workflow_state):
    mock_response = MagicMock()
    mock_response.content = """# Dependency Management

## Production Dependencies

## Security Scan Results
Critical Issues: 2

## License Compatibility
✅ NONE FOUND
"""
    mock_response.tokens_used = 100

    result = await agent._parse_output(mock_response, workflow_state)

    assert result["has_security_issues"] is True


@pytest.mark.anyio
async def test_parse_output_with_license_issues(agent, workflow_state):
    mock_response = MagicMock()
    mock_response.content = """# Dependency Management

## Production Dependencies

## Security Scan Results
Critical Issues: 0

## License Compatibility
GPL license detected
"""
    mock_response.tokens_used = 100

    result = await agent._parse_output(mock_response, workflow_state)

    assert result["has_license_issues"] is True


@pytest.mark.anyio
async def test_parse_output_malformed_blocks(agent, workflow_state):
    content = """```
# Dependency Management
## Production Dependencies
- pkg==1.0
## Security Scan Results
Critical Issues: 0
## License Compatibility
✅ NONE FOUND
```"""
    mock_response = MagicMock()
    mock_response.content = content
    mock_response.tokens_used = 100

    result = await agent._parse_output(mock_response, workflow_state)

    assert result["dependencies_generated"] is True
    # Check that file write was called with stripped content
    args, _ = agent._write_file.call_args
    assert args[0] == "DEPENDENCIES.md"
    assert args[1].startswith("# Dependency Management")
    assert "```" not in args[1]


@pytest.mark.anyio
async def test_parse_output_missing_sections(agent, workflow_state):
    content = """# Dependency Management
Missing Sections
"""
    mock_response = MagicMock()
    mock_response.content = content
    mock_response.tokens_used = 100

    result = await agent._parse_output(mock_response, workflow_state)

    # Should not fail, just pass through
    assert result["dependencies_generated"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "rejected"),
    [
        # Both forms are from runs with a real model.
        (
            "**License Policy:** MIT only (NO GPL)\n- [x] No GPL licenses detected",
            False,
        ),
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
    agent: DependencyResolverAgent,
    workflow_state: WorkflowState,
    text: str,
    rejected: bool,
) -> None:
    response = LLMResponse(
        content=text,
        model="m",
        tokens_used=1,
        tokens_prompt=1,
        tokens_completion=0,
        cost_usd=0.0,
        latency_ms=1,
        provider="p",
        finish_reason="stop",
    )

    result = await agent._parse_output(response, workflow_state)

    assert result["has_license_issues"] is rejected
