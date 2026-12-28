"""What every test needs: settings without real keys, no network, a folder of its own."""

import os
from pathlib import Path

import pytest

ENVIRONMENT = {
    "OPENROUTER_API_KEY": "test-openrouter-key-12345",
    "GOOGLE_API_KEY": "test-google-key-12345",
    "JWT_SECRET_KEY": "test-jwt-secret-key-min-32-chars-long-12345",
}
# The settings are read when a test file imports the app, before any fixture runs. Not
# "setdefault": a test must never use a real key that the developer has set.
os.environ.update(ENVIRONMENT)


@pytest.fixture(autouse=True)
def _set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in ENVIRONMENT.items():
        monkeypatch.setenv(name, value)


@pytest.fixture(autouse=True)
def _no_model_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the list of OpenRouter's models off the network."""

    async def nothing() -> list[object]:
        return []

    monkeypatch.setattr("src.llm.openrouter_account.fetch_models", nothing)


@pytest.fixture(autouse=True)
def _temporary_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Agents write to the current directory by default: keep that out of the repo."""
    monkeypatch.chdir(tmp_path)
