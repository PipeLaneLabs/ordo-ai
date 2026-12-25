"""FastAPI dependencies that authenticate a request and check its permission."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from src.auth.jwt_handler import jwt_service
from src.auth.rbac import check_permission


logger = logging.getLogger(__name__)

# auto_error is off so that a missing header gives 401, not FastAPI's 403.
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> dict[str, Any]:
    """Return the claims of the request's access token.

    Raises:
        HTTPException: 401 if the token is missing, expired or invalid.
    """
    try:
        return jwt_service.verify_token(
            credentials.credentials if credentials else None
        )
    except ExpiredSignatureError as e:
        raise _unauthorized("Token expired") from e
    except InvalidTokenError as e:
        raise _unauthorized("Invalid token") from e


def require(permission: str) -> Callable[..., Awaitable[dict[str, Any]]]:
    """Build a dependency that returns the user if they hold ``permission``.

    The dependency raises HTTPException 403 otherwise.
    """

    async def dependency(
        user: Annotated[dict[str, Any], Depends(get_current_user)],
    ) -> dict[str, Any]:
        if not check_permission(user.get("roles", []), permission):
            logger.warning(
                "Access denied",
                extra={"user_id": user.get("sub"), "required_permission": permission},
            )
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}"
            )
        return user

    return dependency


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )
