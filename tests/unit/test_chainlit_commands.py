"""Which chat messages are commands, and which are requests."""

import pytest

from src.chainlit_app.commands import Command, parse_command


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("start workflow", Command.START),
        ("Start a new workflow", Command.START),
        ("check status", Command.STATUS),
        ("Check the status of my current workflow", Command.STATUS),
        ("What's the progress?", Command.STATUS),
        ("Show me the budget", Command.BUDGET),
        ("Approve.", Command.APPROVE),
        ("Yes, I approve", Command.APPROVE),
        ("reject", Command.REJECT),
        ("Help!", Command.HELP),
    ],
)
def test_commands(text: str, command: Command) -> None:
    assert parse_command(text) is command


@pytest.mark.parametrize(
    "text",
    [
        "Write a function that turns a title into a URL slug, with tests",
        "Start a new workflow to create a FastAPI endpoint",
        "Add a status page",
        "Write a function that works out the cost of an order",
        "Write a form that can reject bad emails",
        "I don't approve",
        "approve nothing",
        "",
    ],
)
def test_requests_are_not_commands(text: str) -> None:
    assert parse_command(text) is None
