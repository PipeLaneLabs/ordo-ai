"""The settings template, the checker and Compose must agree on one .env file."""

from pathlib import Path
from types import ModuleType

import pytest
from dotenv import dotenv_values

from scripts import validate_env
from scripts.create_env import create_env
from src.config import Settings, is_example_secret

ROOT = Path(__file__).parents[2]
SECRETS = {
    "OPENROUTER_API_KEY": "sk-or-v1-0123456789abcdef",
    "GOOGLE_API_KEY": "AIza0123456789abcdef",
    "JWT_SECRET_KEY": "0123456789abcdef" * 4,
    "CHAINLIT_AUTH_SECRET": "fedcba9876543210" * 4,
    "CHAINLIT_PASSWORD": "a-long-chat-password",
}


@pytest.fixture
def checker(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """Point the checker at a copy of the template."""
    env_file = tmp_path / ".env"
    env_file.write_text((ROOT / ".env.example").read_text("utf-8"), "utf-8")
    monkeypatch.setattr(validate_env, "ENV_PATH", env_file)
    # The file decides, not the test environment. monkeypatch restores it after.
    for name, value in dotenv_values(env_file).items():
        monkeypatch.setenv(name, value or "")
    return validate_env


def test_template_budget_reaches_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    values = dotenv_values(ROOT / ".env.example")
    assert "MAX_MONTHLY_BUDGET_USD" in values

    monkeypatch.setenv("MAX_MONTHLY_BUDGET_USD", "3.5")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.max_monthly_budget_usd == 3.5


def test_template_loads_once_the_secrets_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)

    settings = Settings(_env_file=ROOT / ".env.example")  # type: ignore[call-arg]

    assert settings.postgres_host == "localhost"
    assert settings.redis_host == "localhost"
    assert settings.minio_endpoint == "localhost:9000"


def test_checker_refuses_the_untouched_template(
    checker: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert checker.main() == 1
    assert "Example value" in capsys.readouterr().out


def test_checker_accepts_real_values_without_showing_them(
    checker: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)

    assert checker.main() == 0

    output = capsys.readouterr().out
    assert not [name for name, value in SECRETS.items() if value[:8] in output]


def test_checker_refuses_a_short_secret(
    checker: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("JWT_SECRET_KEY", "short")

    assert checker.main() == 1


def test_compose_reads_the_same_file_and_keeps_its_own_hosts() -> None:
    compose = (ROOT / "docker-compose.yml").read_text("utf-8")
    services = compose.split("\n  agent-api:\n")[1].split("\n  prometheus:\n")[0]
    api, ui = services.split("\n  agent-ui:\n")

    for service in (api, ui):
        assert "env_file:\n      - .env\n" in service
        assert "POSTGRES_HOST: postgres\n" in service
        assert "REDIS_HOST: redis\n" in service
        assert "MINIO_ENDPOINT: minio:9000\n" in service


def test_created_env_has_its_own_secrets_and_is_never_replaced(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text((ROOT / ".env.example").read_text("utf-8"))

    assert create_env(tmp_path)
    created = (tmp_path / ".env").read_text("utf-8")
    assert not create_env(tmp_path)

    assert (tmp_path / ".env").read_text("utf-8") == created
    values, example = dotenv_values(tmp_path / ".env"), dotenv_values(
        ROOT / ".env.example"
    )
    assert {name for name in values if values[name] != example[name]} == {
        "JWT_SECRET_KEY",
        "CHAINLIT_AUTH_SECRET",
        "CHAINLIT_PASSWORD",
    }
    for name in ("JWT_SECRET_KEY", "CHAINLIT_AUTH_SECRET", "CHAINLIT_PASSWORD"):
        assert not is_example_secret(values[name] or "")
