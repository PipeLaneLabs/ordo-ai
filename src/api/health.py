"""Whether the server is alive, and whether it can run workflows."""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Response, status
from fastapi.concurrency import run_in_threadpool

from src import __version__
from src.api.schemas import HealthResponse, ReadinessResponse
from src.api.workflow_service import WorkflowService, get_workflow_service
from src.config import settings
from src.storage import sandbox

logger = structlog.get_logger()

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> HealthResponse:
    """Say that the process answers."""
    return HealthResponse(version=__version__)


@router.get(
    "/ready",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def ready(
    response: Response,
    service: Annotated[WorkflowService, Depends(get_workflow_service)],
) -> ReadinessResponse:
    """Try what a workflow needs: saving a run, and the sandbox for its code.

    It answers 503 while one of them does not work. The log has the reason, because
    this route is open to everyone.
    """
    problems = {"saved_runs": service.storage_problem()}
    if settings.sandbox == "required":
        problems["sandbox"] = await run_in_threadpool(sandbox.problem)
    failed = {name: reason for name, reason in problems.items() if reason}
    if failed:
        logger.error("not_ready", **failed)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        ready=not failed, checks={name: name not in failed for name in problems}
    )
