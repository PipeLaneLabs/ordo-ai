"""The state of a workflow, which LangGraph passes from stage to stage."""

from typing import Any, Literal, NotRequired, TypedDict


class WorkflowState(TypedDict):
    """Complete workflow state schema.

    This TypedDict is the single source of truth for workflow execution state.
    Managed by LangGraph. The API saves it as JSON after every stage (ADR-0006).

    All agents interact with this state:
    - Read: Current requirements, architecture, code, etc.
    - Write: Generated artifacts, updated metrics, routing decisions

    An agent returns a changed copy, and never changes the state that it was given.
    """

    # ========== Workflow Identity ==========
    workflow_id: str  # Unique workflow identifier (e.g., "wf_20260122_001")
    user_request: str  # Original user request text

    # ========== Execution State ==========
    current_phase: Literal[
        "planning",  # Tier 1: Requirements → Architecture
        "preparation",  # Tier 2: Tasks → Dependencies → Infrastructure
        "development",  # Tier 3: Code → Tests
        "validation",  # Tier 4: Security → Product validation
        "delivery",  # Tier 5: Documentation → Deployment
        "completed",  # Workflow finished successfully
        "failed",  # Workflow failed (unrecoverable error)
        "paused",  # Awaiting human approval
    ]
    current_task: str  # Current task being executed (e.g., "TASK-011")
    current_agent: str  # Agent currently executing (e.g., "software_engineer")
    rejection_count: int  # Number of times any agent has been rejected
    stage_rejections: dict[str, int]  # The same, for each stage

    # ========== Artifacts (Validated Files) ==========
    requirements: str  # REQUIREMENTS.md content
    architecture: str  # ARCHITECTURE.md content
    tasks: str  # TASKS.md content
    dependencies: str  # DEPENDENCIES.md content
    infrastructure: str  # INFRASTRUCTURE.md content
    observability: str  # OBSERVABILITY.md content

    # Code files (validated by Quality Engineer)
    code_files: dict[str, str]  # {"src/main.py": "content", ...}
    test_files: dict[str, str]  # {"tests/test_main.py": "content", ...}

    # ========== Partial Artifacts (In-Progress Work) ==========
    # Work that hasn't passed validation yet
    # Agents should resume from here on rejection (not regenerate from scratch)
    partial_artifacts: dict[str, dict[str, str]]  # {task_id: {file_path: content}}

    # ========== Reports ==========
    validation_report: str  # Strategy Validator report (VALIDATION_REPORT.md)
    compliance_log: str  # Static Analysis report (COMPLIANCE_LOG.md)
    quality_report: str  # Quality Engineer report (QUALITY_REPORT.md)
    security_report: str  # Security Validator report (SECURITY_REPORT.md)
    acceptance_report: str  # Product Validator report (ACCEPTANCE_REPORT.md)

    # ========== Budget Tracking ==========
    budget_used_tokens: int  # Total tokens consumed so far
    budget_used_usd: float  # Total cost in USD
    budget_remaining_tokens: int  # Remaining token budget
    budget_remaining_usd: float  # Remaining cost budget

    # ========== Quality Gates ==========
    quality_gates_passed: list[str]  # ["tier_1_planning", "tier_2_preparation", ...]
    blocking_issues: list[str]  # Critical issues preventing progression

    # ========== Human Approval ==========
    approval_gate: str  # Name of approval gate (e.g., "tier_3_development")

    # ========== Routing & Deviation Handling ==========
    routing_decision: dict[str, str]  # {target_agent, reason, iteration_count}
    escalation_flag: bool  # Has workflow been escalated to human?

    # ========== Additional State (Dynamic) ==========
    tool_results: NotRequired[dict[str, dict[str, Any]]]  # Static analysis tool results


def create_initial_state(
    workflow_id: str,
    user_request: str,
) -> WorkflowState:
    """Create initial workflow state.

    Args:
        workflow_id: Unique workflow identifier
        user_request: Original user request text

    Returns:
        WorkflowState: Initial state for new workflow
    """
    return {
        # Workflow Identity
        "workflow_id": workflow_id,
        "user_request": user_request,
        # Execution State
        "current_phase": "planning",
        "current_task": "",
        "current_agent": "",
        "rejection_count": 0,
        "stage_rejections": {},
        # Artifacts (Empty at start)
        "requirements": "",
        "architecture": "",
        "tasks": "",
        "dependencies": "",
        "infrastructure": "",
        "observability": "",
        "code_files": {},
        "test_files": {},
        # Partial Artifacts
        "partial_artifacts": {},
        # Reports (Empty at start)
        "validation_report": "",
        "compliance_log": "",
        "quality_report": "",
        "security_report": "",
        "acceptance_report": "",
        # Budget Tracking
        "budget_used_tokens": 0,
        "budget_used_usd": 0.0,
        "budget_remaining_tokens": 500000,  # Default: 500K tokens
        "budget_remaining_usd": 20.0,  # Default: $20
        # Quality Gates
        "quality_gates_passed": [],
        "blocking_issues": [],
        # Human Approval
        "approval_gate": "",
        # Routing
        "routing_decision": {},
        "escalation_flag": False,
    }


def increment_rejection_count(state: WorkflowState) -> WorkflowState:
    """Return the state with one more rejection."""
    return {**state, "rejection_count": state["rejection_count"] + 1}


def update_budget(
    state: WorkflowState, tokens_consumed: int, cost_usd: float
) -> WorkflowState:
    """Return the state with the tokens and the cost of one model call charged."""
    return {
        **state,
        "budget_used_tokens": state["budget_used_tokens"] + tokens_consumed,
        "budget_used_usd": state["budget_used_usd"] + cost_usd,
        "budget_remaining_tokens": state["budget_remaining_tokens"] - tokens_consumed,
        "budget_remaining_usd": state["budget_remaining_usd"] - cost_usd,
    }
