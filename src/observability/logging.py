"""Set up structlog: JSON in production, and readable lines elsewhere."""

from __future__ import annotations

import logging
import sys

import structlog
from structlog.typing import EventDict, Processor

from src import __version__
from src.config import settings


def add_app_context(
    _logger: logging.Logger, _method_name: str, event_dict: EventDict
) -> EventDict:
    """Add application-level context to all log entries.

    Args:
        _logger: Logger instance (unused, required by structlog)
        _method_name: Method name being called (unused, required by structlog)
        event_dict: Event dictionary to enrich

    Returns:
        Enriched event dictionary
    """
    event_dict["service"] = "agent-api"
    event_dict["environment"] = settings.environment
    event_dict["version"] = __version__
    return event_dict


def configure_logging() -> None:
    """Configure structlog for the application.

    Sets up structured logging with:
    - JSON output in production
    - Human-readable console output in development
    - Trace ID and workflow ID propagation
    - Log level filtering based on environment

    Example:
        >>> from src.observability.logging import configure_logging
        >>> configure_logging()
        >>> logger = structlog.get_logger(__name__)
        >>> logger.info("application.started", port=8000)
    """
    # Determine log level
    log_level = getattr(logging, settings.log_level)

    # Configure standard library logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )

    # Shared processors for all environments
    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        add_app_context,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    # Environment-specific processors
    if settings.environment == "production":
        # Production: JSON output for log aggregation
        processors = [
            *shared_processors,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ]
    else:
        # Development: Human-readable console output
        processors = [
            *shared_processors,
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(colors=True),
        ]

    # Configure structlog
    structlog.configure(
        processors=processors,  # type: ignore[arg-type]
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
