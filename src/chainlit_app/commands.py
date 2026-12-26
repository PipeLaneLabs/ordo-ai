"""Tell the chat's commands apart from a request to build something."""

from __future__ import annotations

import re
from enum import Enum


class Command(Enum):
    """What a chat message can ask for, besides building something."""

    START = "start"
    STATUS = "status"
    BUDGET = "budget"
    APPROVE = "approve"
    REJECT = "reject"
    HELP = "help"


_SHOW = r"((check|show|view|what is|whats)( me)?( the| my)? )?"
_PATTERNS = {
    Command.START: r"(start|begin|new)( a| the)?( new)?( workflow)?",
    Command.STATUS: _SHOW
    + r"(current )?(workflow )?(status|progress)( of (my|the)( current)? workflow)?",
    Command.BUDGET: _SHOW + r"(budget|costs?)",
    Command.APPROVE: r"(yes )?(i )?approved?( it| this)?",
    Command.REJECT: r"(no )?(i )?reject(ed)?( it| this)?",
    Command.HELP: r"help|hi|hello|hey|commands|what can (i|you) do",
}


def parse_command(text: str) -> Command | None:
    """Return the command if the whole message is one, and ``None`` otherwise.

    A single word is not enough: "add a status page" is a request, and "I don't
    approve" is not an approval.
    """
    words = " ".join(re.sub(r"[^\w\s]", "", text.lower()).split())
    for command, pattern in _PATTERNS.items():
        if re.fullmatch(pattern, words):
            return command
    return None
