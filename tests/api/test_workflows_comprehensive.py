"""Workflow endpoints over HTTP, with real tokens and a real service."""

from __future__ import annotations

import time
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.workflow_service import WorkflowService, get_workflow_service
from src.auth.jwt_handler import jwt_service
from src.auth.rbac import Role
from src.main import app
from tests.mocks.scripted_agents import make_controller, make_settings


REQUEST = {"user_request": "Build a REST API for notes"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Client whose workflows run on scripted agents and pause once."""
    settings = make_settings(human_approval_tier_4=False, human_approval_final=True)
    service = WorkflowService(settings, lambda _id: make_controller(settings)[0])
    app.dependency_overrides[get_workflow_service] = lambda: service
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def auth(role: Role) -> dict[str, str]:
    token = jwt_service.create_access_token("user-1", [role.value])
    return {"Authorization": f"Bearer {token}"}


DEVELOPER = Role.DEVELOPER


def wait_for(client: TestClient, workflow_id: str, status: str) -> dict[str, object]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        body = client.get(
            f"/workflow/{workflow_id}/status", headers=auth(DEVELOPER)
        ).json()
        if body["status"] == status:
            return dict(body)
        time.sleep(0.02)
    raise AssertionError(f"Workflow never became {status}: {body}")


def start(client: TestClient) -> str:
    response = client.post("/workflow/start", json=REQUEST, headers=auth(DEVELOPER))
    assert response.status_code == 202
    return str(response.json()["workflow_id"])


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/workflow/start"),
        ("GET", f"/workflow/{uuid4()}/status"),
        ("POST", f"/workflow/{uuid4()}/approve"),
        ("GET", f"/workflow/{uuid4()}/budget"),
    ],
)
@pytest.mark.parametrize("token", ["", "Bearer not-a-token", "refresh"])
def test_every_route_needs_a_valid_access_token(
    client: TestClient, method: str, path: str, token: str
) -> None:
    if token == "refresh":
        token = f"Bearer {jwt_service.create_refresh_token('user-1')}"
    headers = {"Authorization": token} if token else {}

    response = client.request(method, path, headers=headers, json=REQUEST)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_viewer_can_read_but_not_start_or_approve(client: TestClient) -> None:
    workflow_id = start(client)
    viewer = auth(Role.VIEWER)

    status = client.get(f"/workflow/{workflow_id}/status", headers=viewer)
    started = client.post("/workflow/start", json=REQUEST, headers=viewer)
    approved = client.post(
        f"/workflow/{workflow_id}/approve",
        json={"decision": "approve"},
        headers=viewer,
    )

    assert (status.status_code, started.status_code, approved.status_code) == (
        200,
        403,
        403,
    )


def test_workflow_runs_pauses_and_completes_after_approval(client: TestClient) -> None:
    workflow_id = start(client)
    wait_for(client, workflow_id, "approval_needed")

    response = client.post(
        f"/workflow/{workflow_id}/approve",
        json={"decision": "approve"},
        headers=auth(DEVELOPER),
    )

    assert response.status_code == 200
    assert wait_for(client, workflow_id, "completed")["progress"] == 100

    budget = client.get(
        f"/workflow/{workflow_id}/budget", headers=auth(DEVELOPER)
    ).json()
    assert budget["used_tokens"] == 140
    assert budget["used_tokens"] + budget["remaining_tokens"] == budget["total_tokens"]


def test_rejection_needs_a_reason_and_is_final(client: TestClient) -> None:
    workflow_id = start(client)
    wait_for(client, workflow_id, "approval_needed")
    url = f"/workflow/{workflow_id}/approve"
    headers = auth(DEVELOPER)

    no_reason = client.post(url, json={"decision": "reject"}, headers=headers)
    rejected = client.post(
        url, json={"decision": "reject", "reason": "Wrong scope"}, headers=headers
    )
    repeated = client.post(url, json={"decision": "approve"}, headers=headers)

    assert no_reason.status_code == 400
    assert rejected.json()["status"] == "rejected"
    assert repeated.status_code == 409


def test_unknown_workflow_is_404(client: TestClient) -> None:
    headers = auth(DEVELOPER)
    for suffix in ("status", "budget"):
        path = f"/workflow/{uuid4()}/{suffix}"
        assert client.get(path, headers=headers).status_code == 404


def test_invalid_input_is_422(client: TestClient) -> None:
    headers = auth(DEVELOPER)
    empty = client.post("/workflow/start", json={"user_request": ""}, headers=headers)
    bad_id = client.get("/workflow/not-a-uuid/status", headers=headers)
    assert (empty.status_code, bad_id.status_code) == (422, 422)
