"""Workflow endpoints: start, follow, approve and check the budget."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from src.api.schemas import (
    ApprovalRequest,
    ApprovalResponse,
    BudgetSummaryResponse,
    WorkflowStartRequest,
    WorkflowStatusResponse,
)
from src.api.workflow_service import (
    NotAwaitingApprovalError,
    WorkflowNotFoundError,
    WorkflowService,
    get_workflow_service,
)
from src.auth.dependencies import require


logger = structlog.get_logger()

router = APIRouter(prefix="/workflow", tags=["workflows"])

Service = Annotated[WorkflowService, Depends(get_workflow_service)]


@router.post(
    "/start",
    response_model=WorkflowStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_workflow(
    request: WorkflowStartRequest,
    service: Service,
    user: Annotated[dict[str, Any], Depends(require("workflow:start"))],
) -> WorkflowStatusResponse:
    """Start a workflow in the background. Poll its status for progress."""
    started = service.start(request.user_request)
    logger.info(
        "workflow_started",
        workflow_id=str(started.workflow_id),
        user_id=user.get("sub"),
        request_length=len(request.user_request),
    )
    return started


@router.get(
    "/{workflow_id}/status",
    response_model=WorkflowStatusResponse,
    dependencies=[Depends(require("workflow:view"))],
)
async def get_workflow_status(
    workflow_id: UUID, service: Service
) -> WorkflowStatusResponse:
    """Return the workflow's phase, progress and spending."""
    return _get_or_404(service, workflow_id)


@router.post("/{workflow_id}/approve", response_model=ApprovalResponse)
async def approve_workflow(
    workflow_id: UUID,
    request: ApprovalRequest,
    service: Service,
    user: Annotated[dict[str, Any], Depends(require("workflow:approve"))],
) -> ApprovalResponse:
    """Approve or reject a workflow that is waiting at an approval gate."""
    if request.decision == "reject" and not request.reason:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Reason is required for rejection"
        )
    approve = request.decision == "approve"
    try:
        updated = service.decide(workflow_id, approve=approve)
    except WorkflowNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found") from e
    except NotAwaitingApprovalError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    logger.info(
        "workflow_decision",
        workflow_id=str(workflow_id),
        user_id=user.get("sub"),
        decision=request.decision,
        reason=request.reason,
    )
    return ApprovalResponse(
        workflow_id=workflow_id,
        decision=request.decision,
        reason=request.reason,
        next_step="Workflow resumed" if approve else "Workflow rejected and stopped",
        status=updated.status,
    )


@router.get(
    "/{workflow_id}/budget",
    response_model=BudgetSummaryResponse,
    dependencies=[Depends(require("workflow:view"))],
)
async def get_workflow_budget(
    workflow_id: UUID, service: Service
) -> BudgetSummaryResponse:
    """Return what the workflow has spent and what it has left."""
    current = _get_or_404(service, workflow_id)
    total_tokens = current.budget_used_tokens + current.budget_remaining_tokens
    total_cost = current.budget_used_cost + current.budget_remaining_cost
    return BudgetSummaryResponse(
        workflow_id=workflow_id,
        total_tokens=total_tokens,
        used_tokens=current.budget_used_tokens,
        remaining_tokens=current.budget_remaining_tokens,
        token_usage_percent=_percent(current.budget_used_tokens, total_tokens),
        total_cost_usd=total_cost,
        used_cost_usd=current.budget_used_cost,
        remaining_cost_usd=current.budget_remaining_cost,
        cost_usage_percent=_percent(current.budget_used_cost, total_cost),
    )


def _get_or_404(service: WorkflowService, workflow_id: UUID) -> WorkflowStatusResponse:
    try:
        return service.get(workflow_id)
    except WorkflowNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found") from e


def _percent(used: float, total: float) -> float:
    return 100 * used / total if total else 0.0
