"""How long the parts take that every step or request goes through.

GitHub measures these each night and reports one that became twice as slow.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.auth.jwt_handler import jwt_service
from src.main import app
from src.storage.run_store import RunStore
from src.storage.workspace import Workspace
from tests.mocks.scripted_agents import make_controller, make_settings, run_to_pause


def test_the_graph_runs_all_stages(benchmark: Any) -> None:
    controller, _ = make_controller(
        make_settings(human_approval_tier_4=False, human_approval_final=False)
    )
    numbers = iter(range(1_000_000))

    state = benchmark(
        lambda: asyncio.run(run_to_pause(controller, f"wf-{next(numbers)}"))
    )

    assert state["current_phase"] == "completed"


def test_a_step_is_saved(benchmark: Any, tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs.db")
    document, prompt = "x" * 100_000, "y" * 50_000
    numbers = iter(range(1_000_000))

    def save() -> None:
        number = next(numbers)
        store.save("run", document, [("a.py", number, prompt)], [(number, prompt, "")])

    benchmark(save)
    assert store.documents() == [document]
    store.close()


def test_the_files_of_a_run_are_read(benchmark: Any, tmp_path: Path) -> None:
    for number in range(100):
        (tmp_path / f"part_{number}.py").write_text("X = 1\n" * 100)

    assert len(benchmark(Workspace(tmp_path).text_files)) == 100


def test_a_signed_in_request_is_answered(benchmark: Any) -> None:
    token = jwt_service.create_access_token("me", ["viewer"])
    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    assert benchmark(client.get, "/workflow").status_code == 200
