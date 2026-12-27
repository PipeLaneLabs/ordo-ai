"""Sign in to the web app."""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from src.auth.jwt_handler import jwt_service
from src.auth.password import LoginLimit, password_matches
from src.auth.rbac import Role
from src.config import settings

logger = structlog.get_logger()

router = APIRouter(prefix="/auth", tags=["auth"])

_LIFETIME = timedelta(hours=12)


class LoginRequest(BaseModel):
    """A name and a password."""

    username: str = Field(..., max_length=100)
    password: str = Field(..., max_length=200)


class LoginResponse(BaseModel):
    """An access token for the other routes."""

    access_token: str
    expires_in: int = Field(..., description="Seconds until the token expires")


@lru_cache(maxsize=1)
def get_login_limit() -> LoginLimit:
    """Return the process-wide limit; tests override this dependency."""
    return LoginLimit()


@router.post("/login")
async def login(
    credentials: LoginRequest,
    request: Request,
    limit: Annotated[LoginLimit, Depends(get_login_limit)],
) -> LoginResponse:
    """Exchange the password from the settings for a token that lasts 12 hours."""
    address = request.client.host if request.client else ""
    if limit.is_locked(address):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many wrong passwords. Wait a minute and try again.",
        )
    if not password_matches(settings, credentials.username, credentials.password):
        limit.add_failure(address)
        logger.warning("login_refused")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong name or password")
    token = jwt_service.create_access_token(
        settings.chainlit_username, [Role.DEVELOPER.value], _LIFETIME
    )
    return LoginResponse(access_token=token, expires_in=int(_LIFETIME.total_seconds()))
