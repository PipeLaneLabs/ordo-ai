"""The settings are checked when the app starts, and their secrets stay out of texts."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from src.config import Settings
from tests.mocks.scripted_agents import make_settings

SECRET = "0123456789abcdef"


@pytest.mark.parametrize(
    ("name", "accepted", "refused"),
    [
        ("google_api_key", "k" * 10, "k" * 9),
        ("jwt_secret_key", "s" * 32, "s" * 31),
        ("app_password", "p" * 12, "p" * 11),
        ("max_tokens_per_workflow", 1, 0),
        ("max_monthly_budget_usd", 0.01, 0),
        ("budget_alert_threshold_pct", 0, -0.1),
        ("budget_alert_threshold_pct", 100, 100.1),
        ("pull_request_repository", "owner/name.py", "owner/name/more"),
        ("log_level", "DEBUG", "LOUD"),
        ("environment", "test", "staging"),
        ("primary_llm_provider", "openrouter", "another"),
    ],
)
def test_each_limit_is_exact(name: str, accepted: Any, refused: Any) -> None:
    assert getattr(make_settings(**{name: accepted}), name) == accepted
    with pytest.raises(ValidationError):
        make_settings(**{name: refused})


@pytest.mark.parametrize(
    "secret",
    [
        "your-super-secret-jwt-key-minimum-32-characters-long-change-this",
        "dev-secret-key-change-in-production-min-32-chars",
    ],
)
def test_a_public_signing_secret_is_refused(secret: str) -> None:
    """Anyone could sign a token with a secret from the public repository."""
    with pytest.raises(ValidationError, match="example value"):
        make_settings(jwt_secret_key=secret)


def test_an_error_does_not_show_what_was_entered() -> None:
    with pytest.raises(ValidationError) as error:
        make_settings(jwt_secret_key="my-short-secret")
    assert "my-short-secret" not in str(error.value)


def test_the_app_needs_one_model_key() -> None:
    none: dict[str, Any] = {"google_api_key": "", "openrouter_api_key": ""}
    with pytest.raises(ValidationError, match="No model key is set"):
        make_settings(**none, openai_api_key="")
    with pytest.raises(ValidationError, match="GOOGLE_API_KEY is missing"):
        make_settings(google_api_key="", primary_llm_provider="google")


def test_production_refuses_to_run_code_without_a_sandbox() -> None:
    assert make_settings(sandbox="off", environment="development")
    with pytest.raises(ValidationError, match="not allowed in production"):
        make_settings(sandbox="off", environment="production")


def test_the_environment_wins_over_the_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAX_MONTHLY_BUDGET_USD", "3.5")
    assert Settings().max_monthly_budget_usd == 3.5  # type: ignore[call-arg]


def test_secrets_are_replaced_by_their_names() -> None:
    settings = make_settings(
        google_api_key=f"google-{SECRET}",
        app_password=f"pass-{SECRET}",
        pull_request_token=f"token-{SECRET}",
    )
    text = f"google-{SECRET} pass-{SECRET} token-{SECRET} admin"
    assert settings.hide_secrets(text) == (
        "[GOOGLE_API_KEY] [APP_PASSWORD] [PULL_REQUEST_TOKEN] admin"
    )
