"""What a monitor, a load balancer and a person at the address see."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from src import __version__
from src.api.workflow_service import WorkflowService, get_workflow_service
from src.auth.jwt_handler import jwt_service
from src.config import settings
from src.main import app
from src.storage import sandbox
from tests.mocks.scripted_agents import make_controller, make_settings


@pytest.fixture
def service() -> WorkflowService:
    test_settings = make_settings()
    return WorkflowService(test_settings, lambda _id: make_controller(test_settings)[0])


@pytest.fixture
def client(
    service: WorkflowService, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(sandbox, "problem", lambda: None)
    app.dependency_overrides[get_workflow_service] = lambda: service
    monkeypatch.setattr("src.main.get_workflow_service", lambda: service)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_needs_no_token_and_names_the_version(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_ready_when_runs_can_be_saved_and_code_can_run(client: TestClient) -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {
        "ready": True,
        "checks": {"saved_runs": True, "sandbox": True},
    }


def test_not_ready_without_a_sandbox_and_the_reason_stays_private(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sandbox, "problem", lambda: "kernel 5.4 at /home/me")
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {
        "ready": False,
        "checks": {"saved_runs": True, "sandbox": False},
    }


def test_the_sandbox_is_not_checked_when_it_is_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "sandbox", "off")
    monkeypatch.setattr(sandbox, "problem", lambda: "none here")
    assert client.get("/ready").json()["checks"] == {"saved_runs": True}


def test_not_ready_when_nothing_can_be_saved(
    client: TestClient, service: WorkflowService, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "storage_problem", lambda: "disk I/O error")
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["saved_runs"] is False


def test_the_address_itself_answers_a_program(client: TestClient) -> None:
    links = client.get("/", headers={"Accept": "application/json"}).json()
    assert links["name"] == "Ordo AI"
    for name in ("docs", "health", "metrics"):
        assert client.get(links[name]).status_code == 200


def test_metrics_count_a_started_workflow(client: TestClient) -> None:
    def started() -> float:
        for line in client.get("/metrics/").text.splitlines():
            if line.startswith("workflows_started_total "):
                return float(line.split()[1])
        raise AssertionError("The metric is missing")

    before = started()
    token = jwt_service.create_access_token("me", ["developer"])
    client.post(
        "/workflow/start",
        json={"user_request": "Build a small service"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert started() == before + 1
