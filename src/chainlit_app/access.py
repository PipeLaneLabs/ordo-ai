"""Who may use the chat UI: one user with a password, from the UI's own address."""

from __future__ import annotations

import hmac
import logging

import chainlit as cl

from src.config import settings
from src.exceptions import ConfigurationError

logger = logging.getLogger(__name__)

# Every example value in .env.example contains this. They are public, so anyone
# could sign in, or sign a login of their own, with one of them.
_EXAMPLE_MARK = "change-this"


def _is_usable(secret: str | None) -> bool:
    return bool(secret) and _EXAMPLE_MARK not in str(secret)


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

    origins = list(config.project.allow_origins)
    if not origins or "*" in origins:
        raise ConfigurationError(
            "CHAINLIT_APP_ROOT",
            "the chat UI would accept every website: "
            "point this at src/chainlit_app, where its settings are",
        )
    # Chainlit turns this check off, and browsers do not make it for WebSockets.
    sio.eio.cors_allowed_origins = origins
    cl.password_auth_callback(authenticate)
