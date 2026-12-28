"""The settings template, the script that copies it and Compose agree on one file."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts.create_env import create_env
from src.config import Settings, is_example_secret

ROOT = Path(__file__).parents[2]
TEMPLATE = (ROOT / ".env.example").read_text("utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text("utf-8")


def values(text: str) -> dict[str, str]:
    return dict(re.findall(r"(?m)^([A-Z_0-9]+)=(.*)$", text))


def test_every_setting_in_the_template_is_one_that_something_reads() -> None:
    known = {name.upper() for name in Settings.model_fields}
    for name in values(TEMPLATE):
        assert name in known or f"${{{name}:-" in COMPOSE, f"{name} does nothing"


def test_the_template_shows_the_real_defaults() -> None:
    fields = Settings.model_fields
    for name, value in values(TEMPLATE).items():
        field = fields.get(name.lower())
        if field is None or not value or name == "JWT_SECRET_KEY":
            continue
        assert str(field.default).lower() in {value.lower(), f"{value}.0"}, name


def test_a_created_file_works_and_has_secrets_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env.example").write_text(TEMPLATE, "utf-8")
    monkeypatch.delenv("JWT_SECRET_KEY")

    assert create_env(tmp_path)

    created = values((tmp_path / ".env").read_text("utf-8"))
    changed = {k for k, v in created.items() if v != values(TEMPLATE)[k]}
    assert changed == {"JWT_SECRET_KEY", "APP_PASSWORD"}
    settings = Settings(_env_file=tmp_path / ".env")  # type: ignore[call-arg]
    assert settings.jwt_secret_key == created["JWT_SECRET_KEY"]
    assert settings.app_password
    assert not is_example_secret(settings.app_password)


def test_an_existing_file_is_never_replaced(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(TEMPLATE, "utf-8")
    (tmp_path / ".env").write_text("MINE=1\n", "utf-8")

    assert not create_env(tmp_path)

    assert (tmp_path / ".env").read_text("utf-8") == "MINE=1\n"


def test_a_template_without_a_secret_is_an_error(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("APP_PASSWORD=\n", "utf-8")
    with pytest.raises(ValueError, match="JWT_SECRET_KEY exactly once"):
        create_env(tmp_path)
    assert not (tmp_path / ".env").exists()


def test_compose_opens_every_port_to_this_computer_only() -> None:
    ports = re.findall(r'- "([^"]*:\d+:\d+)"', COMPOSE)
    assert len(ports) == 3
    assert all(port.startswith("127.0.0.1:") for port in ports)
