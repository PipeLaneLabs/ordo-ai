"""Who may use the chat UI: one user with a password, from the UI's own address."""

from __future__ import annotations

import hmac
import logging
import os

import chainlit as cl

from src.config import is_example_secret, settings
from src.exceptions import ConfigurationError

logger = logging.getLogger(__name__)

# The key that each user brings in playground mode
KEY_NAME = "OPENROUTER_API_KEY"


def _is_usable(secret: str | None) -> bool:
    return bool(secret) and not is_example_secret(str(secret))


async def authenticate(username: str, password: str) -> cl.User | None:
    """Return the user if both the name and the password are right."""
    expected = settings.chainlit_password
    if expected is None or not _is_usable(expected):
        return None
    # Compare both, so that the time taken does not tell which one was wrong.
    name_ok = hmac.compare_digest(
        username.encode(), settings.chainlit_username.encode()
    )
    password_ok = hmac.compare_digest(password.encode(), expected.encode())
    if name_ok and password_ok:
        return cl.User(identifier=settings.chainlit_username)
    logger.warning("Chat UI login refused")
    return None


def _codespace_origin() -> str | None:
    """Return the address of the UI in GitHub Codespaces, or None elsewhere."""
    name = os.environ.get("CODESPACE_NAME")
    domain = os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
    return f"https://{name}-8080.{domain}" if name and domain else None


def protect_ui() -> None:
    """Require a login and refuse other websites, or do not start at all.

    Raises:
        ConfigurationError: If a secret is missing or is an example value, or if
            the settings allow every website.
    """
    for name, value in (
        ("CHAINLIT_PASSWORD", settings.chainlit_password),
        ("CHAINLIT_AUTH_SECRET", settings.chainlit_auth_secret),
    ):
        if not _is_usable(value):
            raise ConfigurationError(
                name, "set a value of your own before starting the chat UI"
            )

    from chainlit.config import config
    from chainlit.server import sio

    if settings.playground_mode:
        # Chainlit asks for the key on its own page and hides it, so that it never
        # becomes a chat message. It stays in the browser and in this session.
        config.project.user_env = [KEY_NAME]
        config.project.mask_user_env = True
        config.project.persist_user_env = False

    origins = list(config.project.allow_origins)
    if not origins or "*" in origins:
        raise ConfigurationError(
            "CHAINLIT_APP_ROOT",
            "the chat UI would accept every website: "
            "point this at src/chainlit_app, where its settings are",
        )
    if codespace := _codespace_origin():
        origins.append(codespace)
    # Chainlit turns this check off, and browsers do not make it for WebSockets.
    sio.eio.cors_allowed_origins = origins
    cl.password_auth_callback(authenticate)
