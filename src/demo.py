"""Run one whole workflow offline: ``python -m src.demo``.

The model's replies are scripted, so no API key or service is needed. Everything
else is real: the graph, the agents, the approval gates, and Black, Ruff, mypy and
pytest running on the files the agents write. The scripted engineer makes a mistake
first, which the static analysis gate catches and the deviation handler routes back.

``--record run.json`` saves the run as JSON.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog

from src.llm.base_client import BaseLLMClient, LLMResponse

if TYPE_CHECKING:
    from src.orchestration.state import WorkflowState


USER_REQUEST = "Create a Python function that turns a title into a URL slug"

_GOOD_CODE = '''\
"""Build URL slugs."""

import re


def slugify(title: str) -> str:
    """Return the title in lower case with hyphens between its words."""
    words = re.findall(r"[a-z0-9]+", title.lower())
    if not words:
        raise ValueError("title has no letters or digits")
    return "-".join(words)
'''
# mypy rejects the list, because the function promises a string.
_FAULTY_CODE = _GOOD_CODE.replace('return "-".join(words)', "return words")

_TESTS = '''\
"""Tests for slugify."""

import pytest

from src.slug import slugify


def test_words_are_joined_with_hyphens() -> None:
    assert slugify("Hello, World!") == "hello-world"


def test_title_without_words_is_rejected() -> None:
    with pytest.raises(ValueError, match="no letters or digits"):
        slugify("!!!")
'''


_CHECKS = '''\
"""What the user asked for: a title becomes a URL slug."""

import random
import re
import string

from src.slug import slugify


def test_every_slug_fits_in_a_url() -> None:
    rng = random.Random(0)
    for _ in range(200):
        title = "a" + "".join(rng.choices(string.printable, k=rng.randint(0, 40)))
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slugify(title))
'''


def _code_reply(code: str) -> str:
    return f"```python:src/__init__.py\n```\n\n```python:src/slug.py\n{code}```\n"


# Text that identifies each agent's prompt, with that agent's replies in order.
# The last reply repeats.
_SCRIPT: dict[str, list[str]] = {
    "# Requirements Analysis Task": [
        "# Requirements\n\nFR-001: `slugify(title)` returns lower-case words joined "
        "by hyphens.\nFR-002: A title without words raises ValueError.\n"
    ],
    "# Requirements Validation Task": [
        "# Requirements Validation Report\n\n**Status:** APPROVED\n\n"
        "**Decision:** APPROVED\n**Blocking Issues:** 0\n"
    ],
    "# System Architecture Design Task": [
        "# Architecture\n\nOne pure function in `src/slug.py`. No I/O, no state.\n"
    ],
    "# Implementation Planning Task": [
        "# Implementation Plan\n\n- **TASK-001** Write `src/slug.py`\n"
        "- **TASK-002** Test FR-001 and FR-002\n"
    ],
    "# Dependency Resolution Task": [
        "# Dependency Management\n\nStandard library only.\n\nCritical Issues: 0\n"
    ],
    "# Infrastructure Setup Task": ["# Infrastructure\n\nNone: this is a library.\n"],
    "# Observability Strategy Task": [
        "# Observability\n\nNone: the function is pure.\n"
    ],
    "You are the Software Engineer Agent": [
        _code_reply(_FAULTY_CODE),
        _code_reply(_GOOD_CODE),
    ],
    # The model always approves. The failed tool still blocks the first attempt.
    "You are the Static Analysis Agent": [
        "```markdown:COMPLIANCE_LOG.md\n# Code Compliance Log\n\nReviewed.\n```\n\n"
        '```json\n{"status": "APPROVED", "critical_issues": []}\n```\n'
    ],
    "# ROOT CAUSE ANALYSIS": [
        '{"root_cause": "slugify returns a list, not a string", '
        '"target_agent": "SoftwareEngineer", "reasoning": "It is a code fault", '
        '"circular_routing_detected": false, "escalate_to_human": false, '
        '"recommended_action": "Join the words"}'
    ],
    "You are the Quality Engineer Agent": [
        f"```python:tests/test_slug.py\n{_TESTS}```\n"
    ],
    "# Security Validation Task": [
        "# Security Report\n\n**Overall Status:** APPROVED\n\n"
        "**Critical Issues (P0):** 0\n**High Issues (P1):** 0\n"
    ],
    "# Product Validation Task": [
        f"```python:tests/acceptance/test_acceptance.py\n{_CHECKS}```\n\n"
        "# Acceptance Report\n\n**Overall Status:** APPROVED\n\n"
        "**Functional Requirements Met:** 2/2\n"
    ],
    "# Documentation Generation Task": [
        '<FILE name="README.md">\n# slug\n\n`slugify("Hello, World!")` returns '
        "`hello-world`.\n</FILE>"
    ],
    "# Deployment Configuration Task": [
        '<FILE name="DEPLOYMENT.md">\n# Deployment\n\nPublish as a Python package.\n'
        "</FILE>"
    ],
}


class ScriptedLLM(BaseLLMClient):
    """Reply to each agent's prompt from the script, free of charge."""

    default_model = "scripted"

    def __init__(self) -> None:
        super().__init__()
        self._calls: dict[str, int] = {}

    async def generate(
        self,
        prompt: str,
        max_tokens: int = 2000,  # noqa: ARG002
        temperature: float = 0.7,  # noqa: ARG002
        stop: list[str] | None = None,  # noqa: ARG002
        model: str | None = None,  # noqa: ARG002
        **_kwargs: object,
    ) -> LLMResponse:
        """Return the next scripted reply for the agent that wrote the prompt.

        Raises:
            LookupError: If no scripted agent matches the prompt.
        """
        # Prompts quote earlier documents, so only the start identifies the agent.
        marker = next((m for m in _SCRIPT if m in prompt[:200]), None)
        if marker is None:
            raise LookupError(f"No scripted reply for: {prompt[:80]!r}")
        replies = _SCRIPT[marker]
        call = self._calls.get(marker, 0)
        self._calls[marker] = call + 1
        content = replies[min(call, len(replies) - 1)]
        tokens_in, tokens_out = self.count_tokens(prompt), self.count_tokens(content)
        return LLMResponse(
            content=content,
            model="scripted",
            tokens_used=tokens_in + tokens_out,
            tokens_prompt=tokens_in,
            tokens_completion=tokens_out,
            cost_usd=0.0,
            latency_ms=0,
            provider="scripted",
            finish_reason="stop",
        )

    def count_tokens(self, text: str) -> int:
        """Estimate tokens at four characters each."""
        return len(text) // 4

    def calculate_cost(
        self,
        tokens_prompt: int,  # noqa: ARG002
        tokens_completion: int,  # noqa: ARG002
    ) -> float:
        """Return zero: scripted replies cost nothing."""
        return 0.0


class Recorder:
    """Collect what each step of a run did, for the demo page."""

    _SUFFIXES = frozenset({".md", ".py"})

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace
        self._files: dict[str, str] = {}
        self.steps: list[dict[str, Any]] = []

    def add(self, state: WorkflowState) -> None:
        """Record one step, with the files that it wrote or changed."""
        files = self._read_files()
        self.steps.append(
            {
                "stage": state["current_task"],
                "status": _status(state),
                "message": self._hide_path(_message(state)),
                "tokens": state["budget_used_tokens"],
                "files": {
                    path: text
                    for path, text in files.items()
                    if self._files.get(path) != text
                },
            }
        )
        self._files = files

    def save(self, path: Path, state: WorkflowState) -> None:
        """Write the whole run as JSON."""
        run = {
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "request": USER_REQUEST,
            "outcome": state["current_phase"],
            "coverage_percent": state["partial_artifacts"].get("coverage_percent"),
            "rejections": state["rejection_count"],
            "estimated_tokens": state["budget_used_tokens"],
            "steps": self.steps,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(run, indent=1), encoding="utf-8")

    def _read_files(self) -> dict[str, str]:
        return {
            path.relative_to(self._workspace).as_posix(): self._hide_path(
                path.read_text(encoding="utf-8")
            )
            for path in sorted(self._workspace.rglob("*"))
            if path.suffix in self._SUFFIXES
            and not any(part.startswith(".") for part in path.parts[-2:])
        }

    def _hide_path(self, text: str) -> str:
        """Remove the directories of the computer that made the recording."""
        return text.replace(str(self._workspace), ".").replace(str(Path.home()), "~")


async def run_demo(
    workspace_dir: Path, recorder: Recorder | None = None
) -> WorkflowState:
    """Run the workflow, approving at each gate, and return the last state."""
    # Settings demands these at import time; the demo contacts none of the services.
    for name in (
        "OPENROUTER_API_KEY",
        "GOOGLE_API_KEY",
        "JWT_SECRET_KEY",
        "POSTGRES_PASSWORD",
        "MINIO_SECRET_KEY",
    ):
        os.environ.setdefault(name, "unused-by-the-offline-demo-placeholder")

    from src.config import settings
    from src.orchestration.factory import build_controller
    from src.storage import sandbox

    # The demo runs only the code in this file, so it is safe without the sandbox.
    reason = sandbox.problem()
    if reason:
        print(f"Running without the sandbox: {reason}")  # noqa: T201

    demo_settings = settings.model_copy(
        update={
            "workspace_dir": str(workspace_dir),
            "human_approval_tier_4": True,
            "human_approval_final": True,
            "sandbox": "off" if reason else settings.sandbox,
        }
    )
    controller = build_controller(demo_settings, "demo", llm_client=ScriptedLLM())

    updates = controller.stream(USER_REQUEST, "demo")
    while True:
        async for state in updates:
            print(_describe(state))  # noqa: T201
            if recorder:
                recorder.add(state)
        if state["current_phase"] != "paused":
            return state
        updates = controller.resume("demo")


def _status(state: WorkflowState) -> str:
    if state["current_phase"] == "paused":
        return "approval"
    if state["current_agent"] == "DeviationHandler":
        return "returned"
    return "rejected" if state["blocking_issues"] else "passed"


def _message(state: WorkflowState) -> str:
    status = _status(state)
    if status == "approval":
        return f"approval gate before {state['approval_gate']}: demo approves"
    if status == "returned":
        return f"sent back to {state['routing_decision']['target_agent']}"
    return state["blocking_issues"][0] if status == "rejected" else ""


def _describe(state: WorkflowState) -> str:
    status, message = _status(state), _message(state)
    if status == "rejected":
        return f"  XX  {state['current_task']}: {message.splitlines()[0]}"
    if status == "passed":
        return f"  ok  {state['current_task']}"
    return f"  {'||' if status == 'approval' else '->'}  {message}"


def main() -> None:
    """Parse the arguments, run the demo and print where its files are."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument(
        "--output", type=Path, help="Directory for the files (default: temporary)"
    )
    parser.add_argument("--record", type=Path, help="Save the run as JSON here")
    args = parser.parse_args()
    output = args.output or Path(tempfile.mkdtemp(prefix="ordo-demo-"))
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL)
    )
    print(f"Request: {USER_REQUEST}\n")  # noqa: T201
    recorder = Recorder(output / "demo") if args.record else None
    state = asyncio.run(run_demo(output, recorder))
    if recorder:
        recorder.save(args.record, state)
    print(  # noqa: T201
        f"\n{state['current_phase'].upper()}: "
        f"coverage {state['partial_artifacts'].get('coverage_percent')}%, "
        f"{state['rejection_count']} rejection, "
        f"{state['budget_used_tokens']:,} estimated tokens\nFiles: {output / 'demo'}"
    )


if __name__ == "__main__":
    main()
