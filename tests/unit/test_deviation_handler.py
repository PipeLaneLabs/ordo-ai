"""
Comprehensive tests for DeviationHandler (Tier 0).

Tests cover:
- Initialization
- Deviation logging
- Error recovery
- State rollback
- Escalation handling
"""

from unittest.mock import MagicMock

import pytest

from src.agents.tier_0.deviation_handler import DeviationHandlerAgent
from src.config import Settings
from src.llm.base_client import BaseLLMClient
from src.orchestration.budget_guard import BudgetGuard


@pytest.fixture
def mock_llm_client():
    """Create mock LLM client."""
    return MagicMock(spec=BaseLLMClient)


@pytest.fixture
def mock_budget_guard():
    """Create mock budget guard."""
    return MagicMock(spec=BudgetGuard)


@pytest.fixture
def mock_settings():
    """Create mock settings."""
    settings = MagicMock(spec=Settings)
    settings.environment = "test"
    settings.human_approval_timeout = 300  # 5 minutes default
    return settings


@pytest.fixture
def deviation_handler(mock_settings, mock_llm_client, mock_budget_guard):
    """Create DeviationHandlerAgent instance."""
    return DeviationHandlerAgent(
        llm_client=mock_llm_client,
        budget_guard=mock_budget_guard,
        settings=mock_settings,
    )


@pytest.fixture
def sample_workflow_state():
    """Create sample workflow state."""
    return {
        "workflow_id": "test-123",
        "user_request": "Test request",
        "current_phase": "development",
        "current_task": "test_task",
        "current_agent": "TestAgent",
        "rejection_count": 0,
        "state_version": 1,
        "requirements": "# Requirements",
        "architecture": "# Architecture",
        "tasks": "# Tasks",
        "code_files": {},
        "test_files": {},
        "partial_artifacts": {},
        "validation_report": "",
        "quality_report": "",
        "security_report": "",
        "budget_used_tokens": 0,
        "budget_used_usd": 0.0,
        "budget_remaining_tokens": 10000,
        "budget_remaining_usd": 100.0,
        "quality_gates_passed": [],
        "blocking_issues": [],
        "awaiting_human_approval": False,
        "approval_gate": "",
        "approval_timeout": "",
        "routing_decision": {},
        "escalation_flag": False,
        "trace_id": "test-123",
        "dependencies": "# Dependencies",
        "infrastructure": "# Infrastructure",
        "observability": "",
        "deviation_log": "",
        "compliance_log": "",
        "acceptance_report": "",
        "agent_token_usage": {},
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
    }


class TestDeviationHandlerInit:
    """Tests for DeviationHandlerAgent initialization."""

    def test_init_with_settings(self, deviation_handler):
        """Test handler initialization with settings."""
        assert deviation_handler.settings is not None
        assert deviation_handler.name == "DeviationHandler"

    def test_init_has_llm_client(self, deviation_handler):
        """Test that initialization sets LLM client."""
        assert deviation_handler.llm_client is not None
