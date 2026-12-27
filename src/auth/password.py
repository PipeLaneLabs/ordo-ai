"""The one user of the web app: a name and a password from the settings."""

from __future__ import annotations

import hmac
import time

from src.config import Settings, is_example_secret

MAX_FAILURES = 5
LOCK_SECONDS = 60


def password_matches(settings: Settings, username: str, password: str) -> bool:
    """Tell whether both are right. No password, or an example one, never is."""
    expected = settings.chainlit_password
    if not expected or is_example_secret(expected):
        return False
    # Compare both, so that the time taken does not tell which one was wrong.
    name_ok = hmac.compare_digest(
        username.encode(), settings.chainlit_username.encode()
    )
    return hmac.compare_digest(password.encode(), expected.encode()) and name_ok


class LoginLimit:
    """Refuse an address for a minute after five wrong passwords."""

    def __init__(self) -> None:
        self._failures: dict[str, list[float]] = {}

    def is_locked(self, address: str) -> bool:
        """Tell whether this address has to wait."""
        return len(self._recent(address)) >= MAX_FAILURES

    def add_failure(self, address: str) -> None:
        """Count one wrong password."""
        self._failures[address] = [*self._recent(address), time.monotonic()]

    def _recent(self, address: str) -> list[float]:
        since = time.monotonic() - LOCK_SECONDS
        recent = [t for t in self._failures.pop(address, []) if t > since]
        if recent:
            self._failures[address] = recent
        return recent
