"""What the chat UI's access check needs from a stand-in for Chainlit."""

import sys
from types import ModuleType, SimpleNamespace
from typing import Any


async def _nothing() -> None:
    return None


def add_access_parts(stub: Any) -> None:
    """Add the login and origin settings. The real ones are tested in integration."""
    stub.User = SimpleNamespace
    stub.password_auth_callback = lambda func: func
    stub.ChatSettings = lambda _inputs: SimpleNamespace(send=_nothing)
    widgets: Any = ModuleType("chainlit.input_widget")
    widgets.Select = widgets.InputWidget = SimpleNamespace
    sys.modules["chainlit.input_widget"] = widgets
    config: Any = ModuleType("chainlit.config")
    config.config = SimpleNamespace(
        project=SimpleNamespace(allow_origins=["http://localhost:8080"])
    )
    server: Any = ModuleType("chainlit.server")
    server.sio = SimpleNamespace(eio=SimpleNamespace(cors_allowed_origins=[]))
    sys.modules["chainlit.config"] = config
    sys.modules["chainlit.server"] = server
