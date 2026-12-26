"""The chat UI's login and origin check, against the real Chainlit server."""

import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parents[2]
UI = ROOT / "src" / "chainlit_app"
# Generated, so that no secret scanner mistakes them for real ones.
PASSWORD = os.urandom(12).hex()
SECRET = os.urandom(32).hex()
SOCKET = "/ws/socket.io/?EIO=4&transport=polling"
OWN_ORIGIN = "http://localhost:8080"
CODESPACE = "https://my-space-8080.app.github.dev"


def _env(**changes: str) -> dict[str, str]:
    return {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "CHAINLIT_APP_ROOT": str(UI),
        "CHAINLIT_PASSWORD": PASSWORD,
        "CHAINLIT_AUTH_SECRET": SECRET,
        **changes,
    }


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Start the chat UI as a user does, and return its address."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    folder = tmp_path_factory.mktemp("ui")
    log = folder / "log"
    command = [sys.executable, "-m", "chainlit", "run", str(UI / "app.py")]
    with log.open("w") as output:
        process = subprocess.Popen(  # noqa: S603
            [*command, "--headless", "--host", "127.0.0.1", "--port", str(port)],
            cwd=folder,
            env=_env(
                CODESPACE_NAME="my-space",
                GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN="app.github.dev",
            ),
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            assert process.poll() is None, log.read_text()
            try:
                httpx.get(url, timeout=2)
                break
            except httpx.TransportError:
                time.sleep(0.5)
        else:
            pytest.fail(log.read_text())
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


def _login(client: httpx.Client, username: str, password: str) -> httpx.Response:
    return client.post("/login", data={"username": username, "password": password})


def _connect(client: httpx.Client) -> str:
    """Open a chat session from the UI's own address, and return the reply.

    The reply starts with 40 if the server accepts the session, and 44 if not.
    """
    headers = {"Origin": OWN_ORIGIN}
    opened = client.get(SOCKET, headers=headers)
    match = re.search(r'"sid":"([^"]+)"', opened.text)
    assert match, opened.text
    url = f"{SOCKET}&sid={match[1]}"
    packet = '40{"sessionId":"s1","clientType":"webapp"}'
    client.post(url, content=packet, headers=headers)
    return client.get(url, headers=headers).text


def test_other_websites_cannot_connect(server: str) -> None:
    with httpx.Client(base_url=server, timeout=10) as client:
        assert _login(client, "admin", PASSWORD).status_code == 200
        for origin in (
            "https://evil.example",
            "https://other-space-8080.app.github.dev",
            "http://localhost:9999",
            "null",
        ):
            reply = client.get(SOCKET, headers={"Origin": origin})
            assert reply.status_code == 400, origin
        for origin in (OWN_ORIGIN, CODESPACE):
            reply = client.get(SOCKET, headers={"Origin": origin})
            assert reply.status_code == 200, origin


@pytest.mark.parametrize(
    ("username", "password"),
    [("admin", "wrong"), ("someone", PASSWORD), ("admin", ""), ("ädmin", "pässword")],
)
def test_wrong_login_is_refused(server: str, username: str, password: str) -> None:
    with httpx.Client(base_url=server, timeout=10) as client:
        assert _login(client, username, password).status_code in (401, 422)
        assert _connect(client).startswith("44")


def test_right_login_opens_a_session(server: str) -> None:
    with httpx.Client(base_url=server, timeout=10) as client:
        assert _login(client, "admin", PASSWORD).status_code == 200
        assert _connect(client).startswith("40")


def test_ui_does_not_start_without_protection(tmp_path: Path) -> None:
    cases = {
        "CHAINLIT_PASSWORD": _env(CHAINLIT_PASSWORD="change-this-password"),
        "CHAINLIT_AUTH_SECRET": _env(CHAINLIT_AUTH_SECRET="change-this-" + SECRET),
        # Chainlit writes default settings there, which allow every website.
        "CHAINLIT_APP_ROOT": _env(CHAINLIT_APP_ROOT=str(tmp_path)),
        "'CHAINLIT_PASSWORD'": {
            k: v for k, v in _env().items() if k != "CHAINLIT_PASSWORD"
        },
    }
    started = {
        name: subprocess.Popen(
            [sys.executable, "-c", "import src.chainlit_app.app"],
            cwd=tmp_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for name, env in cases.items()
    }
    for name, process in started.items():
        output, _ = process.communicate(timeout=60)
        assert process.returncode != 0, name
        assert "ConfigurationError" in output, output
        assert name in output, output
