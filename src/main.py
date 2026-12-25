"""
FastAPI Application Entry Point

Main application with health checks, metrics endpoint, and CORS middleware.
Integrates structured logging and Prometheus metrics collection.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from src import __version__
from src.api.health import router as health_router
from src.api.workflow_service import get_workflow_service
from src.api.workflows import router as workflows_router
from src.config import settings
from src.observability.logging import configure_logging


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

    yield

    # Shutdown
    logger.info("application_shutting_down")

    await get_workflow_service().shutdown()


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


@app.get("/")
async def root() -> dict[str, str]:
    """Root endpoint with API information."""
    return {
        "name": "Multi-Tier Agent Ecosystem API",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
        "metrics": "/metrics",
    }


# Include API routers
app.include_router(health_router)
app.include_router(workflows_router)
