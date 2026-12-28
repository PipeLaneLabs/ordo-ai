"""
API Schemas

Pydantic models for API requests and responses.
Defines data validation and serialization for all API endpoints.
"""

from datetime import datetime
from enum import Enum, StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class WorkflowStatus(StrEnum):
    """Possible workflow statuses."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    APPROVAL_NEEDED = "approval_needed"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"  # The server stopped; a person can continue it


class AgentTier(int, Enum):
    """Agent tiers in the workflow."""

    TIER_0 = 0  # Control & Governance
    TIER_1 = 1  # Planning & Strategy
    TIER_2 = 2  # Preparation
    TIER_3 = 3  # Development
    TIER_4 = 4  # Validation & Security
    TIER_5 = 5  # Integration & Delivery


class WorkflowStartRequest(BaseModel):
    """
    Request schema for starting a new workflow.
    """

    user_request: str = Field(
        ...,
        description="User's natural language request for the workflow",
        min_length=10,
        max_length=4000,
    )
    demo: bool = Field(
        default=False,
        description="Run the scripted example instead, without a model or a cost",
    )
    model: str | None = Field(
        default=None,
        description="Model for planning and documents, from /workflow/options",
    )
    code_model: str | None = Field(
        default=None, description="Model for code and tests, from /workflow/options"
    )
    role_models: dict[str, str] = Field(
        default_factory=dict,
        description="Other models for single roles, by the role's ID",
    )
    priority: int = Field(
        default=1,
        ge=1,
        le=10,
        description="Workflow priority (1-10, higher is more urgent)",
    )
    tags: list[str] = Field(
        default_factory=list, description="Optional tags for categorizing the workflow"
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Optional metadata for the workflow"
    )


class WorkflowStatusResponse(BaseModel):
    """
    Response schema for workflow status.
    """

    workflow_id: UUID = Field(..., description="Unique identifier for the workflow")
    status: WorkflowStatus = Field(..., description="Current status of the workflow")
    current_phase: str = Field(..., description="Current phase of the workflow")
    current_agent: str = Field(..., description="Currently executing agent")
    current_tier: AgentTier = Field(..., description="Current tier of the workflow")
    progress: float = Field(
        ..., ge=0.0, le=100.0, description="Workflow progress percentage"
    )
    created_at: datetime = Field(..., description="Timestamp when workflow was created")
    updated_at: datetime = Field(
        ..., description="Timestamp when workflow was last updated"
    )
    completed_at: datetime | None = Field(
        None, description="Timestamp when workflow was completed"
    )
    budget_used_tokens: int = Field(
        ..., ge=0, description="Number of tokens used by the workflow"
    )
    budget_used_cost: float = Field(
        ..., ge=0.0, description="Cost in USD used by the workflow"
    )
    budget_remaining_tokens: int = Field(
        ..., ge=0, description="Remaining token budget"
    )
    budget_remaining_cost: float = Field(
        ..., ge=0.0, description="Remaining cost budget in USD"
    )


class EventKind(StrEnum):
    """What happened at one step of a run."""

    PASSED = "passed"
    REJECTED = "rejected"
    RETURNED = "returned"
    GAVE_UP = "gave_up"
    APPROVAL_NEEDED = "approval_needed"
    APPROVED = "approved"
    SENT_BACK = "sent_back"
    STOPPED = "stopped"
    INTERRUPTED = "interrupted"
    CONTINUED = "continued"
    PROPOSED = "proposed"  # A pull request was opened
    FAILED = "failed"


class Check(BaseModel):
    """The result of a real tool, not of a model's opinion."""

    name: str
    passed: bool
    detail: str = ""


class RunEvent(BaseModel):
    """One step of a run."""

    number: int
    kind: EventKind
    stage: str = Field(..., description="Graph node that this is about")
    at: datetime
    seconds: float = Field(..., description="Time since the step before")
    tokens: int = 0
    cost: float = 0.0
    target: str | None = Field(None, description="Stage that the work went back to")
    issues: list[str] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list, description="Files that changed")


class FileRevision(BaseModel):
    """One version of a file."""

    event: int = Field(..., description="Number of the event that wrote it")
    text: str


class RunResponse(WorkflowStatusResponse):
    """A run, with everything that happened in it."""

    user_request: str
    demo: bool
    model: str
    code_model: str
    role_models: dict[str, str] = Field(description="Roles with a model of their own")
    running_stage: str | None
    failure: str | None = Field(None, description="Why the run failed")
    pull_request: str | None = Field(None, description="Address of the pull request")
    events: list[RunEvent]


class RunSummary(WorkflowStatusResponse):
    """A run, for a list."""

    user_request: str
    demo: bool
    passed_stages: list[str]
    rejections: int


class ModelChoice(BaseModel):
    """A model and its list price in USD per million tokens."""

    id: str = Field(description="What to send to start a run, such as google:gemini-x")
    provider: str
    name: str
    price_in: float
    price_out: float


class ProviderChoice(BaseModel):
    """A provider whose key is set, and its default models."""

    id: str
    label: str
    model: str
    code_model: str


class RoleChoice(BaseModel):
    """A role that can have a model of its own."""

    id: str
    writes_code: bool = Field(description="It uses code_model unless it has its own")


class PullRequestRequest(BaseModel):
    """Where the finished code goes in the repository from the settings."""

    folder: str = Field(
        "",
        max_length=60,
        pattern=r"^([A-Za-z0-9][A-Za-z0-9._-]*)?$",
        description="A folder for the files; empty means the top one",
    )


class RunOptions(BaseModel):
    """What the user can choose before a run."""

    providers: list[ProviderChoice] = Field(description="The default one is first")
    models: list[ModelChoice]
    roles: list[RoleChoice]
    measured: list[tuple[str, str]] = Field(
        description="Pairs of model and code_model with published results"
    )
    demo_request: str
    repository: str | None = Field(
        None, description="Repository that finished code can go to"
    )


class SendBackRequest(BaseModel):
    """What a person wants changed."""

    comments: str = Field(..., min_length=3, max_length=8000)
    target: Literal["code", "documents"] = "code"


class ApprovalRequest(BaseModel):
    """
    Request schema for approving or rejecting a workflow step.
    """

    decision: str = Field(
        ...,
        description="Approval decision ('approve' or 'reject')",
        pattern="^(approve|reject)$",
    )
    reason: str | None = Field(
        None,
        description="Reason for the decision (required for rejection)",
        max_length=500,
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Optional metadata for the approval"
    )


class ApprovalResponse(BaseModel):
    """
    Response schema for approval actions.
    """

    workflow_id: UUID = Field(..., description="Unique identifier for the workflow")
    decision: str = Field(..., description="Approval decision that was recorded")
    reason: str | None = Field(None, description="Reason for the decision")
    next_step: str = Field(..., description="Description of the next workflow step")
    status: WorkflowStatus = Field(..., description="Updated workflow status")


class BudgetSummaryResponse(BaseModel):
    """
    Response schema for budget summary.
    """

    workflow_id: UUID = Field(..., description="Unique identifier for the workflow")
    total_tokens: int = Field(
        ..., ge=0, description="Total token budget for the workflow"
    )
    used_tokens: int = Field(..., ge=0, description="Tokens used by the workflow")
    remaining_tokens: int = Field(..., ge=0, description="Remaining token budget")
    token_usage_percent: float = Field(
        ..., ge=0.0, le=100.0, description="Percentage of token budget used"
    )
    total_cost_usd: float = Field(..., ge=0.0, description="Total cost budget in USD")
    used_cost_usd: float = Field(
        ..., ge=0.0, description="Cost in USD used by the workflow"
    )
    remaining_cost_usd: float = Field(
        ..., ge=0.0, description="Remaining cost budget in USD"
    )
    cost_usage_percent: float = Field(
        ..., ge=0.0, le=100.0, description="Percentage of cost budget used"
    )


class HealthStatus(StrEnum):
    """Health status values."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class HealthCheckResponse(BaseModel):
    """
    Response schema for health check endpoints.
    """

    status: HealthStatus = Field(..., description="Overall health status")
    timestamp: datetime = Field(..., description="Timestamp of the health check")
    services: dict[str, HealthStatus] = Field(
        ..., description="Health status of individual services"
    )
    details: dict[str, Any] = Field(
        default_factory=dict, description="Additional health check details"
    )


class ReadinessCheckResponse(BaseModel):
    """
    Response schema for readiness check endpoints.
    """

    status: HealthStatus = Field(..., description="Overall readiness status")
    timestamp: datetime = Field(..., description="Timestamp of the readiness check")
    dependencies: dict[str, HealthStatus] = Field(
        ..., description="Readiness status of dependencies"
    )
    details: dict[str, Any] = Field(
        default_factory=dict, description="Additional readiness check details"
    )
