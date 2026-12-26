#!/usr/bin/env python3
"""Create .env from .env.example, with secrets of its own.

It never changes an existing .env and never prints a secret. Values in the real
environment, such as Codespaces secrets, still take precedence over the file.
"""

from __future__ import annotations

import re
import secrets
from pathlib import Path

ROOT = Path(__file__).parents[1]


def create_env(root: Path = ROOT) -> bool:
    """Write ``.env`` in the folder, and return False if there already is one."""
    text = (root / ".env.example").read_text(encoding="utf-8")
    for name, value in {
        "JWT_SECRET_KEY": secrets.token_hex(32),
        "CHAINLIT_AUTH_SECRET": secrets.token_hex(32),
        "CHAINLIT_PASSWORD": secrets.token_urlsafe(15),
    }.items():
        text, count = re.subn(rf"(?m)^{name}=.*$", f"{name}={value}", text)
        if count != 1:
            raise ValueError(f".env.example must set {name} exactly once")
    try:
        with (root / ".env").open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    except FileExistsError:
        return False
    return True


if __name__ == "__main__":
    if create_env():
        print("Created .env. Your chat UI password is CHAINLIT_PASSWORD in that file.")
    else:
        print("Kept the .env that is already there.")
