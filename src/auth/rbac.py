"""Which role may do what."""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

_EVERYTHING = frozenset({"workflow:start", "workflow:approve", "workflow:view"})


class Role(StrEnum):
    """What a user is. A token can name several."""

    ADMIN = "admin"
    DEVELOPER = "developer"
    VIEWER = "viewer"


PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ADMIN: _EVERYTHING,
    Role.DEVELOPER: _EVERYTHING,
    Role.VIEWER: frozenset({"workflow:view"}),
}


def check_permission(user_roles: Iterable[str], required_permission: str) -> bool:
    """Return whether one of the roles holds the permission. Unknown roles hold none."""
    known = {role.value for role in Role}
    return any(
        required_permission in PERMISSIONS[Role(role)]
        for role in user_roles
        if role in known
    )
