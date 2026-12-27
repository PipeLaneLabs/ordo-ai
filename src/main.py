"""
FastAPI Application Entry Point

Main application with health checks, metrics endpoint, and CORS middleware.
Integrates structured logging and Prometheus metrics collection.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from prometheus_client import make_asgi_app

from src import __version__
from src.api.controllers import shared_budget_guard
from src.api.health import router as health_router
from src.api.login import router as login_router
from src.api.web import WEB_DIR, web_app
from src.api.workflow_service import get_workflow_service
from src.api.workflows import router as workflows_router
from src.config import settings
from src.observability.logging import configure_logging
from src.orchestration.factory import require_sandbox
from src.storage.run_store import RunStore

configure_logging()
logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """
    Application lifespan context manager.
    Handles startup and shutdown events.
    """
    # Startup
    logger.info(
        "application_starting",
        environment=settings.environment,
        log_level=settings.log_level,
        version=__version__,
    )

    # Say at the start, and not in the middle of a paid run, that code cannot run.
    require_sandbox(settings)

    service = get_workflow_service()
    service.open(RunStore(Path(settings.runs_database)))
    # The monthly limit must also hold for what was spent before a restart.
    shared_budget_guard().current_month_used_usd = service.spent_this_month()

    yield

    # Shutdown
    logger.info("application_shutting_down")

    await service.shutdown()


# Create FastAPI app
app = FastAPI(
    title="Multi-Tier Agent Ecosystem",
    description="LangGraph-native multi-agent system for automated SDLC",
    version=__version__,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8080",
        "https://localhost:8080",
        "http://localhost:3000",  # Grafana
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Prometheus metrics endpoint
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)


if WEB_DIR.is_dir():
    app.mount("/app", web_app(WEB_DIR))


@app.get("/", response_model=None)
async def root(request: Request) -> Response | dict[str, str]:
    """Send a browser to the web app, and give a program the API's addresses."""
    if WEB_DIR.is_dir() and "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("app/")
    return {
        "name": "Multi-Tier Agent Ecosystem API",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
        "metrics": "/metrics",
    }


# Include API routers
app.include_router(health_router)
app.include_router(login_router)
app.include_router(workflows_router)
