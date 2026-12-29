"""Create and check the signed tokens (JWT) that open the API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import structlog
from jwt.exceptions import InvalidTokenError

from src.config import settings

logger = structlog.get_logger()

_ALGORITHM = "HS256"
_LIFETIME = timedelta(hours=1)


class JWTAuthService:
    """Sign and check tokens, which hold the user's name and roles.

    There is no list of tokens on the server: the signature is the proof.
    """

    def __init__(self) -> None:
        """Take the signing secret from the settings, which check its strength."""
        self.secret_key = settings.jwt_secret_key

    def create_access_token(
        self, user_id: str, roles: list[str], expires_delta: timedelta = _LIFETIME
    ) -> str:
        """Return a signed token for a user.

        Args:
            user_id: The name of the user.
            roles: What the user may do; see ``src.auth.rbac``.
            expires_delta: How long the token is valid.
        """
        now = datetime.now(UTC)
        claims = {
            "sub": user_id,
            "roles": roles,
            "iat": now,
            "exp": now + expires_delta,
        }
        return jwt.encode(claims, self.secret_key, algorithm=_ALGORITHM)

    def verify_token(self, token: str | None) -> dict[str, Any]:
        """Return the claims of a token.

        Raises:
            ExpiredSignatureError: If the token is too old.
            InvalidTokenError: If it is missing, has no end, or we did not sign it.
        """
        if not token:
            raise InvalidTokenError("Missing token")
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                self.secret_key,
                algorithms=[_ALGORITHM],
                options={"require": ["exp", "sub"]},
            )
        except InvalidTokenError as e:
            logger.warning("token_refused", reason=str(e))
            raise
        return claims


# One instance for the application
jwt_service = JWTAuthService()
