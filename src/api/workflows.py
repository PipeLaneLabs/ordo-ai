"""Workflow endpoints: start, follow, approve and check the budget."""

from __future__ import annotations

import io
import zipfile
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, status

from src.api.schemas import (
    ApprovalRequest,
    ApprovalResponse,
    BudgetSummaryResponse,
    FileRevision,
    ModelChoice,
    RunOptions,
    RunResponse,
    RunSummary,
    SendBackRequest,
    WorkflowStartRequest,
    WorkflowStatusResponse,
)
from src.api.workflow_service import (
    ControllerFactory,
    NotAwaitingApprovalError,
    WorkflowNotFoundError,
    WorkflowService,
    get_workflow_service,
    shared_budget_guard,
)
from src.auth.dependencies import require
from src.config import settings
from src.demo import USER_REQUEST as DEMO_REQUEST
from src.demo import ScriptedLLM
from src.llm.factory import create_llm_client
from src.llm.google_client import GoogleClient
from src.observability.trace import LogEntry, LogText
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.controller import OrchestrationController
from src.orchestration.factory import build_controller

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
    if request.demo:
        started = service.start(DEMO_REQUEST, _demo_controller, demo=True)
    else:
        models = _chosen_models(request)
        factory = _factory(models) if request.model or request.code_model else None
        started = service.start(request.user_request, factory, models=models)
    logger.info(
        "workflow_started",
        workflow_id=str(started.workflow_id),
        user_id=user.get("sub"),
        request_length=len(request.user_request),
    )
    return started


@router.get("", dependencies=[Depends(require("workflow:view"))])
async def list_workflows(service: Service) -> list[RunSummary]:
    """List the workflows since the server started, the newest first."""
    return service.list_runs()


@router.get("/options", dependencies=[Depends(require("workflow:view"))])
async def get_options() -> RunOptions:
    """Return the models that a workflow can use, with their list prices."""
    model, code_model = _default_models()
    prices = GoogleClient.PRICES if settings.primary_llm_provider == "google" else {}
    return RunOptions(
        provider=settings.primary_llm_provider,
        model=model,
        code_model=code_model,
        models=[
            ModelChoice(id=name, price_in=price_in, price_out=price_out)
            for name, (price_in, price_out) in prices.items()
        ],
        demo_request=DEMO_REQUEST,
    )


@router.get(
    "/{workflow_id}",
    response_model=RunResponse,
    dependencies=[Depends(require("workflow:view"))],
)
async def get_workflow(workflow_id: UUID, service: Service) -> RunResponse:
    """Return a workflow with everything that happened in it."""
    _get_or_404(service, workflow_id)
    return service.run(workflow_id)


@router.get("/{workflow_id}/files", dependencies=[Depends(require("workflow:view"))])
async def get_workflow_files(
    workflow_id: UUID, service: Service
) -> dict[str, list[FileRevision]]:
    """Return every version of every file that the workflow wrote."""
    _get_or_404(service, workflow_id)
    return service.files(workflow_id)


@router.get("/{workflow_id}/logs", dependencies=[Depends(require("workflow:view"))])
async def get_workflow_logs(workflow_id: UUID, service: Service) -> list[LogEntry]:
    """List every model call and tool run of the workflow, the oldest first."""
    _get_or_404(service, workflow_id)
    return service.logs(workflow_id)


@router.get(
    "/{workflow_id}/logs/{number}",
    dependencies=[Depends(require("workflow:view"))],
)
async def get_workflow_log_text(
    workflow_id: UUID, number: int, service: Service
) -> LogText:
    """Return the full texts of one model call or tool run."""
    _get_or_404(service, workflow_id)
    try:
        return service.log_text(workflow_id, number)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Log entry not found") from e


@router.get(
    "/{workflow_id}/download",
    response_class=Response,
    dependencies=[Depends(require("workflow:view"))],
)
async def download_workflow(workflow_id: UUID, service: Service) -> Response:
    """Return the newest version of every file as one ZIP file."""
    _get_or_404(service, workflow_id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, revisions in service.files(workflow_id).items():
            archive.writestr(path, revisions[-1].text)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{workflow_id}.zip"'},
    )


@router.post("/{workflow_id}/send-back", response_model=WorkflowStatusResponse)
async def send_workflow_back(
    workflow_id: UUID,
    request: SendBackRequest,
    service: Service,
    user: Annotated[dict[str, Any], Depends(require("workflow:approve"))],
) -> WorkflowStatusResponse:
    """Return a waiting workflow to an agent, with comments on what to change."""
    _get_or_404(service, workflow_id)
    target = "tier_5_docs" if request.target == "documents" else "tier_3_engineer"
    try:
        updated = service.send_back(workflow_id, target, request.comments)
    except NotAwaitingApprovalError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    logger.info(
        "workflow_sent_back",
        workflow_id=str(workflow_id),
        user_id=user.get("sub"),
        target=target,
    )
    return updated


@router.post(
    "/{workflow_id}/stop",
    response_model=WorkflowStatusResponse,
    dependencies=[Depends(require("workflow:start"))],
)
async def stop_workflow(workflow_id: UUID, service: Service) -> WorkflowStatusResponse:
    """Stop a workflow, so that it spends no more."""
    _get_or_404(service, workflow_id)
    return service.stop(workflow_id)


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


def _default_models() -> tuple[str, str]:
    if settings.primary_llm_provider == "google":
        return settings.google_model, settings.google_code_model
    return settings.openrouter_model, settings.openrouter_model


def _chosen_models(request: WorkflowStartRequest) -> tuple[str, str]:
    """Return the two models to use, and refuse one that is not on offer."""
    default, code_default = _default_models()
    chosen = request.model or default, request.code_model or code_default
    offered = {default, code_default}
    if settings.primary_llm_provider == "google":
        offered |= set(GoogleClient.PRICES)
    if not offered.issuperset(chosen):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown model")
    return chosen


def _factory(models: tuple[str, str]) -> ControllerFactory:
    model, code_model = models
    return lambda workflow_id: build_controller(
        settings,
        workflow_id,
        llm_client=create_llm_client(settings, model=model),
        code_llm_client=create_llm_client(settings, model=code_model, for_code=True),
        budget_guard=shared_budget_guard(),
    )


def _demo_controller(workflow_id: str) -> OrchestrationController:
    """Build a run whose replies are scripted. Its tools and its gates are real."""
    return build_controller(
        settings, workflow_id, llm_client=ScriptedLLM(), budget_guard=BudgetGuard()
    )


def _get_or_404(service: WorkflowService, workflow_id: UUID) -> WorkflowStatusResponse:
    try:
        return service.get(workflow_id)
    except WorkflowNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found") from e


def _percent(used: float, total: float) -> float:
    return 100 * used / total if total else 0.0
