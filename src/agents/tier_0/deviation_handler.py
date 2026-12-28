"""Deviation Handler Agent for root cause analysis and rejection routing.

Tier 0 agent that:
- Analyzes agent rejections using LLM reasoning
- Routes to correct agent for fixes
- Detects circular routing (infinite loops)
- Escalates to human after max iterations
- Maintains DEVIATION_LOG.md for traceability
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

from src.agents.base_agent import BaseAgent, unfence
from src.config import Settings
from src.exceptions import HumanApprovalTimeoutError
from src.llm.base_client import BaseLLMClient, LLMResponse
from src.observability.trace import StageTrace
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.state import WorkflowState
from src.storage.workspace import Workspace

logger = structlog.get_logger()


class DeviationHandlerAgent(BaseAgent):
    """Tier 0 agent for rejection analysis and routing.

    Routes to appropriate agent based on RCA.
    Detects infinite loops and escalates to human.

    Attributes:
        max_routing_iterations: Maximum times same agent can be routed (default: 3)
        deviation_log_path: Path to DEVIATION_LOG.md
        max_log_entries: Maximum entries before archiving (default: 100)
    """

    def __init__(
        self,
        llm_client: BaseLLMClient,
        budget_guard: BudgetGuard,
        settings: Settings,
        max_routing_iterations: int = 3,
        max_log_entries: int = 100,
        workspace: Workspace | None = None,
        trace: StageTrace | None = None,
    ) -> None:
        """Initialize Deviation Handler Agent.

        Args:
            llm_client: LLM client
            budget_guard: Budget guard instance
            settings: Application settings
            max_routing_iterations: Max times same agent can be re-invoked
            max_log_entries: Max entries in DEVIATION_LOG.md before archive
            workspace: Where DEVIATION_LOG.md is kept (default: current directory)
            trace: Records the model calls (default: kept nowhere)
        """
        super().__init__(
            name="DeviationHandler",
            llm_client=llm_client,
            budget_guard=budget_guard,
            settings=settings,
            token_budget=8000,
            workspace=workspace,
            trace=trace,
        )
        self.max_routing_iterations = max_routing_iterations
        self.deviation_log_path = Path("DEVIATION_LOG.md")
        self.max_log_entries = max_log_entries

    async def _rework_notes(self, _state: WorkflowState) -> str:
        """Return nothing: the rejected work is another agent's, and in the prompt."""
        return ""

    async def _build_prompt(
        self,
        state: WorkflowState,
        **kwargs: object,
    ) -> str:
        """Build RCA prompt for LLM.

        Args:
            state: Current workflow state
            **kwargs: Additional context (rejection_reason, rejecting_agent)

        Returns:
            Formatted prompt for root cause analysis
        """
        rejection_reason = kwargs.get("rejection_reason", "Unknown rejection")
        rejecting_agent = kwargs.get(
            "rejecting_agent", state.get("current_agent", "Unknown")
        )

        prompt = f"""# ROOT CAUSE ANALYSIS - Agent Rejection

## Workflow Context
**Workflow ID:** {state['workflow_id']}
**User Request:** {state['user_request']}
**Current Phase:** {state['current_phase']}
**Rejecting Agent:** {rejecting_agent}
**Rejection Count:** {state['rejection_count']}

## Rejection Details
**Reason:** {rejection_reason}

## Blocking Issues
{self._format_blocking_issues(state.get('blocking_issues', []))}

## Recent Artifacts
**Requirements:** {'Present' if state.get('requirements') else 'Missing'}
**Architecture:** {'Present' if state.get('architecture') else 'Missing'}
**Code Files:** {len(state.get('code_files', {}))} files
**Test Files:** {len(state.get('test_files', {}))} files

## Source Code
{await self._python_files("src")}

## Tests
{await self._python_files("tests")}

## Earlier Decisions in This Run
{(await self._read_if_exists("DEVIATION_LOG.md") or "None")[-3000:]}

## Your Task
Analyze the rejection and determine:

1. **Root Cause:** What is the underlying issue causing this rejection?
2. **Target Agent:** Which agent should handle the fix?
   - RequirementsStrategy: Ambiguous/missing requirements
   - SolutionArchitect: Architectural inconsistency
   - ImplementationPlanner: Task breakdown issues
   - DependencyResolver: Missing/conflicting dependencies
   - SoftwareEngineer: Code implementation bugs
   - QualityEngineer: The tests are missing, do not cover enough, or expect a wrong
     result. Work out the right result yourself before you blame the code
   - ProductValidator: An acceptance check expects a wrong result. Work it out first
   - Documentation: An example in a document fails, but the code is right
   Linting, type and security problems are for the SoftwareEngineer: the agents that
   found them only check.
   When a check of behaviour failed, trace one failing input by hand through the test and
   through the code, signs and units included, before you decide which one is wrong. If
   the same failure came back after a fix, suspect the other side.
3. **Circular Routing Check:** Is this the same agent being re-invoked repeatedly?
4. **Escalation Needed:** Escalate only if no agent can fix this. An open choice is not
   a reason: the target agent makes it and records an assumption.

## Response Format
Respond with JSON:
```json
{{
  "root_cause": "Clear explanation of the underlying issue",
  "target_agent": "AgentName",
  "reasoning": "Why this agent should handle the fix",
  "circular_routing_detected": false,
  "escalate_to_human": false,
  "recommended_action": "Specific action the target agent should take"
}}
```
"""
        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse RCA output and routing decision.

        Args:
            response: LLM response with RCA analysis
            state: Current workflow state

        Returns:
            Routing decision dictionary

        Raises:
            InfiniteLoopDetectedError: If circular routing detected
            HumanApprovalTimeoutError: If escalation required
        """
        # Extract JSON from response
        try:
            parsed = json.loads(unfence(response.content))
        except json.JSONDecodeError:
            parsed = None
        # A reply without a usable answer goes to the Software Engineer.
        analysis = {
            "root_cause": "Unable to parse LLM response",
            "target_agent": "SoftwareEngineer",
            "reasoning": "Default routing due to parse error",
            "circular_routing_detected": False,
            "escalate_to_human": False,
            "recommended_action": "Review and fix blocking issues",
            **(parsed if isinstance(parsed, dict) else {}),
        }

        # Check circular routing
        if self._check_circular_routing(state, analysis["target_agent"]):
            analysis["circular_routing_detected"] = True
            analysis["escalate_to_human"] = True

        # Check max iterations
        # Counted for each stage, so that a large project is not stopped by three
        # unrelated faults. The controller limits the steps of the whole run.
        rejections = (state.get("stage_rejections") or {}).get(
            state["current_task"], state["rejection_count"]
        )
        if rejections >= self.max_routing_iterations:
            analysis["escalate_to_human"] = True
            analysis["reasoning"] = (
                f"Max iterations ({self.max_routing_iterations}) reached"
            )

        # Append to deviation log
        await self._append_deviation_log(state, analysis)

        # Escalate if needed
        if analysis["escalate_to_human"]:
            raise HumanApprovalTimeoutError(
                gate_name="deviation_escalation",
                timeout_seconds=self.settings.human_approval_timeout,
                details={
                    "root_cause": analysis["root_cause"],
                    "rejection_count": state["rejection_count"],
                    "circular_routing": analysis["circular_routing_detected"],
                },
            )

        return {
            "routing_decision": {
                "target_agent": self._map_agent_to_tier(analysis["target_agent"]),
                "root_cause": analysis["root_cause"],
                "reasoning": analysis["reasoning"],
                "iteration_count": state["rejection_count"] + 1,
            },
            "escalation_flag": False,
        }

    def _get_temperature(self) -> float:
        """Use low temperature for deterministic reasoning."""
        return 0.2

    def _check_circular_routing(self, state: WorkflowState, target_agent: str) -> bool:
        """Check if target agent is being repeatedly invoked.

        Args:
            state: Current workflow state
            target_agent: Proposed target agent

        Returns:
            True if circular routing detected
        """
        # Check routing history from state
        routing_history = state.get("routing_decision", {})
        if not routing_history:
            return False

        # Simple check: has this agent been routed to recently?
        recent_target = routing_history.get("target_agent", "")
        return bool(target_agent in recent_target and state["rejection_count"] >= 2)

    def _map_agent_to_tier(self, agent_name: str) -> str:
        """Map agent name to tier node identifier.

        Args:
            agent_name: Agent name from LLM response

        Returns:
            Tier node identifier for LangGraph routing
        """
        mapping = {
            "RequirementsStrategy": "tier_1_requirements",
            "StrategyValidator": "tier_1_requirements",
            "SolutionArchitect": "tier_1_architect",
            "ImplementationPlanner": "tier_2_planner",
            "DependencyResolver": "tier_2_dependencies",
            "SoftwareEngineer": "tier_3_engineer",
            # These only check, so what they found goes to the engineer.
            "StaticAnalysisAgent": "tier_3_engineer",
            "QualityEngineer": "tier_3_quality",
            "SecurityValidator": "tier_3_engineer",
            "ProductValidator": "tier_4_product",
            "Documentation": "tier_5_docs",
            "DocumentationAgent": "tier_5_docs",
            "DeploymentAgent": "tier_5_deployment",
        }
        return mapping.get(
            agent_name, "tier_3_engineer"
        )  # Default to Software Engineer

    async def _append_deviation_log(
        self,
        state: WorkflowState,
        analysis: dict[str, Any],
    ) -> None:
        """Append deviation entry to DEVIATION_LOG.md.

        Archives log if exceeds max_log_entries.

        Args:
            state: Current workflow state
            analysis: RCA analysis results
        """
        # Check if log needs archiving
        if self._check_file_exists(str(self.deviation_log_path)):
            await self._maybe_archive_log()

        # Format entry
        timestamp = datetime.now(UTC).isoformat()
        entry = f"""
---

## Deviation Entry - {timestamp}

**Workflow ID:** {state['workflow_id']}
**Rejecting Agent:** {state.get('current_agent', 'Unknown')}
**Rejection Count:** {state['rejection_count']}

**Root Cause:**
{analysis.get('root_cause', 'N/A')}

**Routing Decision:**
- **Target Agent:** {analysis.get('target_agent', 'N/A')}
- **Reasoning:** {analysis.get('reasoning', 'N/A')}
- **Recommended Action:** {analysis.get('recommended_action', 'N/A')}

**Flags:**
- Circular Routing: {analysis.get('circular_routing_detected', False)}
- Escalation: {analysis.get('escalate_to_human', False)}

"""
        await self._append_to_file(str(self.deviation_log_path), entry)

    async def _maybe_archive_log(self) -> None:
        """Archive DEVIATION_LOG.md if exceeds max_log_entries."""
        if not self._check_file_exists(str(self.deviation_log_path)):
            return

        # Count entries (sections starting with ##)
        content = await self._read_if_exists(str(self.deviation_log_path))
        if not content:
            return

        entry_count = content.count("## Deviation Entry")

        if entry_count >= self.max_log_entries:
            # Archive to DEVIATION_LOG_archive_{timestamp}.md
            timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            archive_path = Path(f"DEVIATION_LOG_archive_{timestamp}.md")
            await self._write_file(str(archive_path), content)

            # Create new log with header
            header = f"""# Deviation Log

**Purpose:** Track agent rejections and routing decisions for root cause analysis.
**Max Entries:** {self.max_log_entries} (auto-archives when exceeded)
**Archived:** {timestamp}

"""
            await self._write_file(str(self.deviation_log_path), header)

    def _format_blocking_issues(self, issues: list[str]) -> str:
        """Format blocking issues list for prompt.

        Args:
            issues: List of blocking issues

        Returns:
            Formatted string
        """
        if not issues:
            return "None"

        return "\n".join(f"- {issue}" for issue in issues)
