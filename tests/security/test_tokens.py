"""Only a token that this server signed, and that is still valid, opens the API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from freezegun import freeze_time
from hypothesis import given
from hypothesis import strategies as st

from src.auth.jwt_handler import jwt_service
from src.auth.rbac import Role, check_permission


def signed(key: str | None = None, algorithm: str = "HS256", **changes: Any) -> str:
    """Sign claims the way an attacker, or an older version, might."""
    claims = {
        "sub": "admin",
        "roles": ["admin"],
        "exp": datetime.now(UTC) + timedelta(hours=1),
        **changes,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key or jwt_service.secret_key, algorithm=algorithm)


@given(name=st.text(min_size=1), roles=st.lists(st.text()))
def test_a_token_returns_the_name_and_roles_it_was_made_for(
    name: str, roles: list[str]
) -> None:
    claims = jwt_service.verify_token(jwt_service.create_access_token(name, roles))
    assert (claims["sub"], claims["roles"]) == (name, roles)


def test_a_token_ends_at_its_time() -> None:
    with freeze_time("2026-01-01 12:00:00") as clock:
        token = jwt_service.create_access_token("a", [], timedelta(minutes=30))
        clock.move_to("2026-01-01 12:29:59")
        assert jwt_service.verify_token(token)
        clock.move_to("2026-01-01 12:30:00")
        with pytest.raises(jwt.ExpiredSignatureError):
            jwt_service.verify_token(token)


@pytest.mark.parametrize(
    "token",
    [
        None,
        "",
        "not-a-token",
        "a.b.c",
        signed(key="another-secret-of-more-than-32-characters"),
        signed(exp=None),
        signed(sub=None),
        jwt.encode({"sub": "admin", "roles": ["admin"]}, None, algorithm="none"),
        signed(algorithm="HS512"),
    ],
    ids=[
        "missing",
        "empty",
        "no token",
        "three parts",
        "signed by somebody else",
        "without an end",
        "without a name",
        "unsigned",
        "another algorithm",
    ],
)
def test_every_other_token_is_refused(token: str | None) -> None:
    with pytest.raises(jwt.InvalidTokenError):
        jwt_service.verify_token(token)


def test_changed_claims_break_the_signature() -> None:
    viewer = jwt_service.create_access_token("a", ["viewer"]).split(".")
    admin = jwt_service.create_access_token("a", ["admin"]).split(".")
    with pytest.raises(jwt.InvalidSignatureError):
        jwt_service.verify_token(".".join([viewer[0], admin[1], viewer[2]]))


@pytest.mark.parametrize(
    ("roles", "may_view", "may_start"),
    [
        ([Role.ADMIN], True, True),
        ([Role.DEVELOPER], True, True),
        ([Role.VIEWER], True, False),
        ([Role.VIEWER, Role.DEVELOPER], True, True),
        ([], False, False),
        (["Admin", "root", ""], False, False),
    ],
)
def test_what_each_role_may_do(
    roles: list[str], may_view: bool, may_start: bool
) -> None:
    assert check_permission(roles, "workflow:view") is may_view
    assert check_permission(roles, "workflow:start") is may_start
    assert check_permission(roles, "workflow:approve") is may_start
    assert not check_permission(roles, "workflow:delete")
