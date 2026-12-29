"""The routes that the web app uses, with the real graph and real tokens."""

from __future__ import annotations

import io
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import main
from src.api import controllers, workflows
from src.api.github import GitHub
from src.api.login import get_login_limit
from src.api.schemas import EventKind
from src.api.web import web_app
from src.api.workflow_service import WorkflowService, get_workflow_service
from src.auth.jwt_handler import jwt_service
from src.auth.password import LoginLimit
from src.config import settings as app_settings
from src.demo import ScriptedLLM
from src.exceptions import LLMProviderError
from src.llm import catalog
from src.llm.factory import create_llm_client
from src.llm.openrouter_account import Model
from src.main import app
from src.orchestration.factory import build_controller
from tests.mocks.scripted_agents import make_controller, make_settings, route_to
from tests.unit.test_github import FakeGitHub

PASSWORD = "a-password-for-the-tests"
REQUEST = {"user_request": "Build a REST API for notes"}


@pytest.fixture
def make_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., TestClient]]:
    """Build a signed-in client whose workflows run on the given agents."""
    monkeypatch.setattr(app_settings, "app_username", "admin")
    monkeypatch.setattr(app_settings, "app_password", PASSWORD)
    limit = LoginLimit()
    app.dependency_overrides[get_login_limit] = lambda: limit
    clients = []

    def make(factory: Any = None, **agents: Any) -> TestClient:
        settings = make_settings()
        service = WorkflowService(
            settings, factory or (lambda _id: make_controller(settings, agents)[0])
        )
        app.dependency_overrides[get_workflow_service] = lambda: service
        client = TestClient(app).__enter__()
        clients.append(client)
        token = sign_in(client).json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)
    app.dependency_overrides.clear()


def sign_in(client: TestClient, password: str = PASSWORD) -> Any:
    return client.post("/auth/login", json={"username": "admin", "password": password})


def start(client: TestClient, **request: Any) -> str:
    response = client.post("/workflow/start", json={**REQUEST, **request})
    assert response.status_code == 202, response.text
    return str(response.json()["workflow_id"])


def wait(client: TestClient, run_id: str, *statuses: str) -> dict[str, Any]:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        run = client.get(f"/workflow/{run_id}").json()
        if run["status"] in statuses:
            return dict(run)
        time.sleep(0.02)
    raise AssertionError(run)


def kinds(run: dict[str, Any]) -> list[tuple[str, str]]:
    return [(event["kind"], event["stage"]) for event in run["events"]]


def test_a_wrong_password_is_refused_and_then_locked(
    make_client: Callable[..., TestClient],
) -> None:
    client = make_client()

    answers = [sign_in(client, "wrong").status_code for _ in range(6)]

    assert answers == [401] * 5 + [429]
    assert sign_in(client).status_code == 429


@pytest.mark.parametrize("password", [None, "change-this-to-your-own-password"])
def test_nobody_signs_in_without_a_password_of_their_own(
    make_client: Callable[..., TestClient],
    monkeypatch: pytest.MonkeyPatch,
    password: str | None,
) -> None:
    client = make_client()
    monkeypatch.setattr(app_settings, "app_password", password)

    assert sign_in(client, password or "").status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/workflow"),
        ("GET", "/workflow/options"),
        ("GET", "/workflow/{id}"),
        ("GET", "/workflow/{id}/files"),
        ("GET", "/workflow/{id}/logs"),
        ("GET", "/workflow/{id}/logs/0"),
        ("GET", "/workflow/{id}/download"),
        ("POST", "/workflow/{id}/send-back"),
        ("POST", "/workflow/{id}/stop"),
    ],
)
def test_routes_need_a_token_and_a_known_run(
    make_client: Callable[..., TestClient], method: str, path: str
) -> None:
    client = make_client()
    path = path.replace("{id}", "00000000-0000-0000-0000-000000000000")
    body = {"comments": "Change it"}

    if path.count("/") > 1 and "options" not in path:
        assert client.request(method, path, json=body).status_code == 404
    del client.headers["Authorization"]
    assert client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize(
    ("role", "path"),
    [
        ("nobody", "/workflow/{id}/logs"),
        ("nobody", "/workflow/{id}/logs/0"),
        ("nobody", "/workflow/{id}/files"),
        ("nobody", "/workflow/{id}/download"),
        ("viewer", "/workflow/{id}/send-back"),
        ("viewer", "/workflow/{id}/stop"),
    ],
)
def test_a_role_without_the_permission_is_refused(
    make_client: Callable[..., TestClient], role: str, path: str
) -> None:
    client = make_client()
    token = jwt_service.create_access_token("user-1", [role])
    path = path.replace("{id}", "00000000-0000-0000-0000-000000000000")
    method = "POST" if role == "viewer" else "GET"

    response = client.request(
        method,
        path,
        json={"comments": "Change it"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_the_logs_show_every_model_call_and_tool_run(
    make_client: Callable[..., TestClient],
) -> None:
    settings = make_settings()
    client = make_client(
        lambda run_id: build_controller(settings, run_id, llm_client=ScriptedLLM())
    )
    run_id = start(client)
    run = wait(client, run_id, "approval_needed")

    logs = client.get(f"/workflow/{run_id}/logs").json()

    models = [entry for entry in logs if entry["kind"] == "model"]
    tools = [entry for entry in logs if entry["kind"] == "tool"]
    # Every token that was charged belongs to a call in the log.
    charged = sum(entry["tokens_in"] + entry["tokens_out"] for entry in models)
    assert charged == run["budget_used_tokens"]
    assert {entry["title"] for entry in models} == {"scripted"}
    assert all(entry["state"] != "running" for entry in logs)
    # The script makes a mistake first, which mypy finds.
    runs = [entry for entry in tools if entry["title"].startswith("python -m mypy")]
    assert [entry["exit_code"] for entry in runs] == [1, 0]
    assert [entry["state"] for entry in runs] == ["failed", "done"]
    mypy = runs[-1]

    first = client.get(f"/workflow/{run_id}/logs/{models[0]['number']}").json()
    assert REQUEST["user_request"] in first["given"]
    assert first["result"].strip()
    output = client.get(f"/workflow/{run_id}/logs/{mypy['number']}").json()["result"]
    assert "Success: no issues found" in output
    for number in (len(logs), -1):
        assert client.get(f"/workflow/{run_id}/logs/{number}").status_code == 404


def test_a_run_shows_its_steps_and_what_runs_now(
    make_client: Callable[..., TestClient],
) -> None:
    blocked = {"security_status": "REJECTED", "security_findings": ["bandit: B602"]}
    passed = {"security_status": "APPROVED", "security_findings": []}
    client = make_client(
        tier_4_security=[blocked, passed],
        tier_0_deviation=[route_to("tier_3_quality")],
    )

    run = wait(client, start(client), "approval_needed", "failed")

    steps = kinds(run)
    rejected = steps.index(("rejected", "tier_4_security"))
    assert steps[rejected + 1] == ("returned", "tier_4_security")
    assert run["events"][rejected + 1]["target"] == "tier_3_quality"
    assert run["events"][rejected]["checks"] == [
        {"name": "bandit", "passed": False, "detail": ""}
    ]
    assert steps[-1] == ("approval_needed", "tier_5_docs")
    assert run["running_stage"] is None
    listed = client.get("/workflow").json()[0]
    assert listed["rejections"] == 1
    assert "tier_4_product" in listed["passed_stages"]


def test_a_person_can_send_work_back_and_the_agents_hear_why(
    make_client: Callable[..., TestClient],
) -> None:
    settings = make_settings()
    prompts: list[str] = []

    class Listening(ScriptedLLM):
        async def generate(self, prompt: str, *args: Any, **kwargs: Any) -> Any:
            prompts.append(prompt)
            return await super().generate(prompt, *args, **kwargs)

    client = make_client(
        lambda run_id: build_controller(settings, run_id, llm_client=Listening())
    )
    run_id = start(client)
    wait(client, run_id, "approval_needed")
    first = client.get(f"/workflow/{run_id}/files").json()
    prompts.clear()

    response = client.post(
        f"/workflow/{run_id}/send-back", json={"comments": "Keep the accents"}
    )

    assert response.json()["status"] == "in_progress"
    run = wait(client, run_id, "approval_needed", "failed")
    assert run["status"] == "approval_needed"
    steps = kinds(run)
    sent = steps.index(("sent_back", "tier_5_docs"))
    assert steps[sent + 1] == ("passed", "tier_3_engineer")
    assert steps[-1] == ("approval_needed", "tier_5_docs")
    assert "Software Engineer" in prompts[0][:100]
    assert "A person asked for a change: Keep the accents" in prompts[0]
    # The product check judges by the request, so it has to know as well.
    assert all("Keep the accents" in p for p in prompts if "# Product" in p[:40])

    # The scripted engineer's first try was wrong, so its file has two versions.
    assert [r["event"] for r in first["src/slug.py"]] == sorted(
        r["event"] for r in first["src/slug.py"]
    )
    assert len(first["src/slug.py"]) == 2
    archive = zipfile.ZipFile(
        io.BytesIO(client.get(f"/workflow/{run_id}/download").content)
    )
    assert "src/slug.py" in archive.namelist()
    assert not [name for name in archive.namelist() if "cache" in name]


def test_documents_can_be_sent_back_only_once_they_exist(
    make_client: Callable[..., TestClient],
) -> None:
    client = make_client()
    run_id = start(client)
    body = {"comments": "Add an example", "target": "documents"}
    wait(client, run_id, "approval_needed")
    assert client.post(f"/workflow/{run_id}/send-back", json=body).status_code == 409

    client.post(f"/workflow/{run_id}/approve", json={"decision": "approve"})
    run = wait(client, run_id, "approval_needed")
    assert kinds(run)[-1] == ("approval_needed", "tier_5_deployment")
    assert client.post(f"/workflow/{run_id}/send-back", json=body).status_code == 200
    run = wait(client, run_id, "approval_needed", "completed")
    assert kinds(run)[-3:] == [
        ("sent_back", "tier_5_deployment"),
        ("passed", "tier_5_docs"),
        ("approval_needed", "tier_5_deployment"),
    ]


def test_a_stopped_run_stays_stopped(make_client: Callable[..., TestClient]) -> None:
    client = make_client()
    run_id = start(client)
    wait(client, run_id, "approval_needed")

    assert client.post(f"/workflow/{run_id}/stop").json()["status"] == "cancelled"
    assert client.post(f"/workflow/{run_id}/stop").json()["status"] == "cancelled"

    run = client.get(f"/workflow/{run_id}").json()
    assert kinds(run)[-1][0] == "stopped"
    assert kinds(run)[-2][0] != "stopped"
    body = {"decision": "approve"}
    assert client.post(f"/workflow/{run_id}/approve", json=body).status_code == 409


@pytest.mark.parametrize(
    ("details", "reason"),
    [
        ({"status_code": 402}, "credit"),
        ({"status_code": 429}, "credit"),
        ({"status_code": 503}, "busy"),
        ({}, "logs"),
    ],
)
def test_a_failed_run_says_why_without_leaking_the_error(
    make_client: Callable[..., TestClient], details: dict[str, Any], reason: str
) -> None:
    error = LLMProviderError("secret details", "google", details)
    client = make_client(tier_1_architect=[error])

    run = wait(client, start(client), "failed")

    assert reason in run["failure"]
    assert "secret" not in str(run)


def test_the_demo_run_never_asks_a_model(
    make_client: Callable[..., TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(controllers, "create_llm_client", None)
    client = make_client()

    run = wait(client, start(client, demo=True), "approval_needed", "failed")

    assert run["status"] == "approval_needed"
    assert run["demo"]
    assert run["budget_used_cost"] == 0


def test_only_offered_models_can_run(make_client: Callable[..., TestClient]) -> None:
    client = make_client()
    options = client.get("/workflow/options").json()
    offered = [model["id"] for model in options["models"]]
    assert options["providers"][0]["model"] in offered

    for wrong in (
        {"model": "expensive"},
        {"role_models": {"tier_3_engineer": "expensive"}},
        {"role_models": {"somebody": offered[0]}},
        # Its key is not set.
        {"model": "openai:gpt-6-luna"},
    ):
        response = client.post("/workflow/start", json={**REQUEST, **wrong})
        assert response.status_code == 422, wrong


@pytest.mark.parametrize("provider", ["google", "openai", "openrouter"])
def test_the_app_shows_only_the_provider_whose_key_is_set(
    make_client: Callable[..., TestClient],
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
) -> None:
    for name in ("google", "openai", "openrouter"):
        key = "a-key-for-the-tests" if name == provider else None
        monkeypatch.setattr(app_settings, f"{name}_api_key", key)
    monkeypatch.setattr(app_settings, "primary_llm_provider", provider)
    listed = AsyncMock(return_value=[Model("a/b", "B", 0.1, 0.2)])
    monkeypatch.setattr("src.llm.openrouter_account.fetch_models", listed)
    monkeypatch.setattr(catalog, "_openrouter", catalog._OpenRouterList())

    options = make_client().get("/workflow/options").json()

    assert [shown["id"] for shown in options["providers"]] == [provider]
    assert {model["provider"] for model in options["models"]} == {provider}
    assert "a-key-for-the-tests" not in str(options)


def test_each_role_asks_the_model_that_was_chosen_for_it(
    make_client: Callable[..., TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "google_api_key", "a-key-for-the-tests")
    monkeypatch.setattr(app_settings, "openai_api_key", "a-key-for-the-tests")
    asked: dict[str, str] = {}

    def without_network(settings: Any, model: str, **_: Any) -> Any:
        client = create_llm_client(settings, model)
        scripted = ScriptedLLM()
        scripted.default_model = f"{type(client).__name__} {client.default_model}"
        return scripted

    monkeypatch.setattr(controllers, "create_llm_client", without_network)
    client = make_client()
    run_id = start(
        client,
        model="google:gemini-3.5-flash-lite",
        code_model="openai:gpt-6.1-terra",
        role_models={
            "tier_1_architect": "openai:gpt-6.2-sol",
            "tier_3_engineer": "google:gemini-3.8-flash",
        },
    )

    run = wait(client, run_id, "approval_needed", "failed")

    assert run["role_models"]["tier_3_engineer"] == "google:gemini-3.8-flash"
    for entry in client.get(f"/workflow/{run_id}/logs").json():
        if entry["kind"] == "model":
            asked[entry["stage"]] = entry["title"]
    assert asked["tier_1_requirements"] == "GoogleClient gemini-3.5-flash-lite"
    assert asked["tier_1_validator"] == "OpenAIClient gpt-6.1-terra"
    assert asked["tier_1_architect"] == "OpenAIClient gpt-6.2-sol"
    assert asked["tier_3_engineer"] == "GoogleClient gemini-3.8-flash"


def test_the_web_app_loads_nothing_from_elsewhere(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Ordo</h1>")
    server = FastAPI()
    server.mount("/app", web_app(tmp_path))

    response = TestClient(server).get("/app/")

    assert response.text == "<h1>Ordo</h1>"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-cache"


def test_a_demo_run_survives_a_restart_of_the_app(
    make_client: Callable[..., TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real agents and tools, and the app's own start and stop."""

    def restart() -> TestClient:
        service = WorkflowService(app_settings, controllers.demo_controller)
        monkeypatch.setattr(main, "get_workflow_service", lambda: service)
        client = make_client()
        app.dependency_overrides[get_workflow_service] = lambda: service
        return client

    client = restart()
    run_id = start(client, demo=True)
    before = wait(client, run_id, "approval_needed")
    files = client.get(f"/workflow/{run_id}/files").json()
    steps = client.get(f"/workflow/{run_id}/logs").json()
    prompt = client.get(f"/workflow/{run_id}/logs/0").json()
    client.__exit__(None, None, None)

    client = restart()
    assert client.get(f"/workflow/{run_id}").json() == before
    assert client.get(f"/workflow/{run_id}/files").json() == files
    assert client.get(f"/workflow/{run_id}/logs").json() == steps
    assert client.get(f"/workflow/{run_id}/logs/0").json() == prompt
    assert client.post(f"/workflow/{run_id}/continue").status_code == 409

    for _ in range(2):
        response = client.post(
            f"/workflow/{run_id}/approve", json={"decision": "approve"}
        )
        assert response.status_code == 200
        done = wait(client, run_id, "approval_needed", "completed", "failed")
    assert done["status"] == "completed"
    assert client.get("/workflow").json()[0]["passed_stages"][-1] == "tier_5_deployment"


def approve_all(client: TestClient, run_id: str) -> dict[str, Any]:
    while True:
        run = wait(client, run_id, "approval_needed", "completed", "failed")
        if run["status"] != "approval_needed":
            return run
        body = {"decision": "approve"}
        assert client.post(f"/workflow/{run_id}/approve", json=body).is_success


def test_finished_code_becomes_a_pull_request(
    make_client: Callable[..., TestClient],
) -> None:
    """The real demo run, up to the requests that GitHub would get."""
    server = FakeGitHub()
    client = make_client()
    app.dependency_overrides[workflows.get_github] = lambda: GitHub(
        "me/products", "token", httpx.MockTransport(server)
    )
    run_id = start(client, demo=True)
    path = f"/workflow/{run_id}/pull-request"
    wait(client, run_id, "approval_needed")
    early = client.post(path, json={"folder": ""})
    assert early.status_code == 409
    assert not server.requests  # Nothing leaves before a person approved it all
    assert approve_all(client, run_id)["status"] == "completed"

    server.fail["POST", "/pulls"] = 403
    refused = client.post(path, json={"folder": "slug"})
    assert refused.status_code == 502
    assert "may not do this" in refused.json()["detail"]
    assert client.get(f"/workflow/{run_id}").json()["pull_request"] is None

    first = client.post(path, json={"folder": "slug"})
    again = client.post(path, json={"folder": "slug"})

    assert first.json() == again.json() == {"url": server.pulls[0]["html_url"]}
    assert len(server.pulls) == 1
    run = client.get(f"/workflow/{run_id}").json()
    assert run["pull_request"] == server.pulls[0]["html_url"]
    assert run["events"][-1]["kind"] == EventKind.PROPOSED
    files = server.trees[server.commits[server.refs[server.pulls[0]["head"]]]["tree"]]
    assert "slug/src/slug.py" in files
    assert "slug/README.md" in files
    assert files["README.md"] == "old"
    assert not [name for name in files if "REQUIREMENTS" in name or ".github" in name]
    body = server.pulls[0]["body"]
    assert "| pytest | passed | `2 passed" in body
    assert "scripted demo" in body


@pytest.mark.parametrize("folder", ["../up", ".github", "a/b", "-x", "a" * 61])
def test_the_folder_cannot_be_a_trick(
    make_client: Callable[..., TestClient], folder: str
) -> None:
    client = make_client()
    app.dependency_overrides[workflows.get_github] = lambda: None
    path = f"/workflow/{start(client)}/pull-request"
    assert client.post(path, json={"folder": folder}).status_code == 422


def test_a_pull_request_needs_settings_and_the_right_to_approve(
    make_client: Callable[..., TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "pull_request_token", None)
    client = make_client()
    path = f"/workflow/{start(client)}/pull-request"
    assert client.get("/workflow/options").json()["repository"] is None
    assert "PULL_REQUEST_TOKEN" in client.post(path, json={}).json()["detail"]

    viewer = jwt_service.create_access_token("v", ["viewer"])
    headers = {"Authorization": f"Bearer {viewer}"}
    assert client.post(path, json={}, headers=headers).status_code == 403
    assert client.post(path, json={}, headers={"Authorization": ""}).status_code == 401
