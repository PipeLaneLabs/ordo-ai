"""What the server writes: lines for a program in production, for people elsewhere."""

from __future__ import annotations

import json

import pytest
import structlog

from src import __version__
from src.config import settings
from src.observability.logging import configure_logging


@pytest.mark.parametrize("environment", ["production", "development"])
def test_each_line_names_the_version_and_the_run(
    environment: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(settings, "environment", environment)
    before = structlog.get_config()
    try:
        configure_logging()
        structlog.get_logger("test").warning("stage_rejected", workflow_id="wf-1")
    finally:
        structlog.configure(**before)

    [line] = caplog.messages
    if environment == "production":
        entry = json.loads(line)
        assert entry["event"] == "stage_rejected"
        assert entry["workflow_id"] == "wf-1"
        assert entry["version"] == __version__
        assert entry["level"] == "warning"
    else:
        assert "stage_rejected" in line
        assert not line.startswith("{")
