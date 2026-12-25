"""Chainlit Conversational UI Application.

Starts workflows, shows their progress and budget, and takes approval decisions.
Every figure comes from ``WorkflowService``, which runs the workflow in this process.

Acceptance Criteria:
- UI-001: Display workflow progress (current phase, current agent)
- UI-002: Human approval gates (approve/reject with reason)
- UI-003: Budget usage display
- UI-004: Real-time updates via WebSocket
"""

from __future__ import annotations

import logging
import uuid
from uuid import UUID

import chainlit as cl

from src.api.schemas import WorkflowStatus, WorkflowStatusResponse
from src.api.workflow_service import get_workflow_service
from src.chainlit_app.access import protect_ui
from src.chainlit_app.models import (
    chosen_models,
    controller_factory,
    key_problem,
    offer_models,
)
from src.config import settings
from src.exceptions import WorkflowError
from src.observability.logging import bind_workflow_context

logger = logging.getLogger(__name__)

protect_ui()

POLL_SECONDS = 1

_RUNNING = (WorkflowStatus.PENDING, WorkflowStatus.IN_PROGRESS)
_OUTCOMES = {
    WorkflowStatus.APPROVAL_NEEDED: (
        "# Approval Needed\n\nReview the files, then reply **approve** or **reject**."
    ),
    WorkflowStatus.COMPLETED: "# Workflow Completed",
    WorkflowStatus.FAILED: "# Workflow Failed\n\nThe server log has the reason.",
    WorkflowStatus.REJECTED: "# Workflow Rejected",
    WorkflowStatus.CANCELLED: "# Workflow Cancelled",
}

_PLAYGROUND_NOTE = """
**This is a playground: your own OpenRouter key pays for your workflows.** Use a key
with a low spending limit. To change it, click the key icon at the top of the page,
then start a new chat.
"""


@cl.on_chat_start
async def on_chat_start() -> None:
    """Initialize chat session with workflow context.

    Sets up user session, initializes workflow state,
    and displays welcome message with available actions.
    """
    session_id = str(uuid.uuid4())
    cl.user_session.set("session_id", session_id)  # type: ignore[no-untyped-call]
    cl.user_session.set("workflow_id", None)  # type: ignore[no-untyped-call]

    bind_workflow_context(
        workflow_id=session_id,
        trace_id=session_id,
    )

    logger.info(
        "Chainlit session initialized",
        extra={"session_id": session_id},
    )

    welcome_msg = f"""
# Welcome to Multi-Tier Agent Ecosystem

**Session ID:** `{session_id}`

## Available Actions:
1. **Start Workflow** - Begin a new multi-tier agent workflow
2. **Check Status** - View current workflow progress
3. **Approve/Reject** - Respond to human approval gates
4. **View Budget** - Monitor token usage and costs

## Budget Limits:
- **Monthly Budget:** ${settings.max_monthly_budget_usd:.2f}
- **Per-Workflow Limit:** {settings.max_tokens_per_workflow:,} tokens

## Models:
Click the gear in the message box to choose them. Prices are USD per million tokens,
in / out.
{_PLAYGROUND_NOTE if settings.playground_mode else ""}
Type your request or select an action below.
"""

    await cl.Message(content=welcome_msg).send()  # type: ignore[no-untyped-call]
    await offer_models()


@cl.on_message
async def on_message(message: cl.Message) -> None:
    """Handle incoming chat messages.

    Routes user input to appropriate workflow action:
    - Start new workflow
    - Check workflow status
    - Submit approval decision
    - Query budget information

    Args:
        message: Incoming chat message from user
    """
    user_input = message.content.strip().lower()
    session_id = cl.user_session.get("session_id")  # type: ignore[no-untyped-call]
    workflow_id = cl.user_session.get("workflow_id")  # type: ignore[no-untyped-call]

    bind_workflow_context(
        workflow_id=workflow_id or session_id,
        trace_id=workflow_id or session_id,
    )

    try:
        if "start" in user_input or "new" in user_input:
            await _handle_start_workflow(message)
        elif "status" in user_input or "progress" in user_input:
            await _handle_check_status(message)
        elif "approve" in user_input or "reject" in user_input:
            await _handle_approval(message)
        elif "budget" in user_input or "cost" in user_input:
            await _handle_budget_query(message)
        else:
            await _handle_generic_request(message)

    except WorkflowError as e:
        logger.error(
            "Workflow error in message handler",
            extra={"error": str(e), "session_id": session_id},
        )
        await cl.Message(
            content=f"Error: {e!s}\n\nPlease try again or contact support."
        ).send()  # type: ignore[no-untyped-call]
    except Exception:
        logger.exception(
            "Unexpected error in message handler",
            extra={"session_id": session_id},
        )
        await cl.Message(
            content="An unexpected error occurred. Please try again later."
        ).send()  # type: ignore[no-untyped-call]


async def _handle_start_workflow(_message: cl.Message) -> None:
    """Handle workflow start request.

    Prompts user for workflow description and initiates
    multi-tier agent execution with real-time progress updates.

    Args:
        _message: Chat message containing workflow request
    """
    session_id = cl.user_session.get("session_id")  # type: ignore[no-untyped-call]

    if problem := await key_problem():
        await cl.Message(content=f"{problem}\n{_PLAYGROUND_NOTE}").send()  # type: ignore[no-untyped-call]
        return

    # Collect workflow description
    workflow_description = await cl.AskUserMessage(
        content="Please describe the task you want the agent team to complete:",
        timeout=300,
    ).send()

    if not workflow_description:
        await cl.Message(content="Workflow cancelled - no description provided.").send()  # type: ignore[no-untyped-call]
        return

    description = workflow_description["output"]
    model, code_model = chosen_models()
    workflow_id = (
        get_workflow_service().start(description, controller_factory()).workflow_id
    )
    cl.user_session.set("workflow_id", str(workflow_id))  # type: ignore[no-untyped-call]
    bind_workflow_context(workflow_id=str(workflow_id), trace_id=str(workflow_id))
    logger.info(
        "Workflow started from Chainlit",
        extra={"workflow_id": str(workflow_id), "session_id": session_id},
    )

    await cl.Message(
        content=(
            f"# Workflow Started\n\n**Workflow ID:** `{workflow_id}`\n"
            f"**Task:** {description[:200]}\n"
            f"**Models:** `{model}`, and `{code_model}` for code"
        )
    ).send()  # type: ignore[no-untyped-call]
    await _follow_workflow(workflow_id)


async def _follow_workflow(workflow_id: UUID) -> None:
    """Report each new stage until the workflow pauses or ends."""
    service = get_workflow_service()
    last_agent = ""
    while (current := service.get(workflow_id)).status in _RUNNING:
        if current.current_agent != last_agent:
            last_agent = current.current_agent
            await cl.Message(
                content=(
                    f"**{last_agent}** finished "
                    f"({current.current_phase}, {current.progress:.0f}% done)"
                )
            ).send()  # type: ignore[no-untyped-call]
        await cl.sleep(POLL_SECONDS)
    await cl.Message(content=_OUTCOMES[current.status]).send()  # type: ignore[no-untyped-call]


async def _current_status() -> WorkflowStatusResponse | None:
    """Return this session's workflow, or tell the user there is none."""
    workflow_id = cl.user_session.get("workflow_id")  # type: ignore[no-untyped-call]
    if workflow_id:
        return get_workflow_service().get(UUID(workflow_id))
    await cl.Message(content="No active workflow. Start a new workflow first.").send()  # type: ignore[no-untyped-call]
    return None


async def _handle_check_status(_message: cl.Message) -> None:
    """Show the workflow's phase, last agent and progress."""
    current = await _current_status()
    if current is None:
        return
    await cl.Message(content=f"""
# Workflow Status

**Workflow ID:** `{current.workflow_id}`
**Status:** {current.status.value}
**Phase:** {current.current_phase}
**Last agent:** {current.current_agent or "None yet"}
**Progress:** {current.progress:.0f}%
**Last updated:** {current.updated_at.isoformat()}
""").send()  # type: ignore[no-untyped-call]


async def _handle_approval(message: cl.Message) -> None:
    """Approve or reject the paused workflow, then follow it if it continues."""
    current = await _current_status()
    if current is None:
        return
    # "reject" wins, so "reject, do not approve" is never read as an approval.
    approve = "reject" not in message.content.lower()
    updated = get_workflow_service().decide(current.workflow_id, approve=approve)
    logger.info(
        "Human approval recorded",
        extra={"workflow_id": str(current.workflow_id), "approved": approve},
    )
    await cl.Message(
        content=f"# Approval Recorded\n\n**Decision:** {'Approved' if approve else 'Rejected'}"
    ).send()  # type: ignore[no-untyped-call]
    if updated.status in _RUNNING:
        await _follow_workflow(current.workflow_id)


async def _handle_budget_query(_message: cl.Message) -> None:
    """Show what the workflow has spent and has left."""
    current = await _current_status()
    if current is None:
        return
    await cl.Message(content=f"""
# Budget Summary

| | Used | Remaining |
|---|---|---|
| Tokens | {current.budget_used_tokens:,} | {current.budget_remaining_tokens:,} |
| Cost | ${current.budget_used_cost:.4f} | ${current.budget_remaining_cost:.2f} |
""").send()  # type: ignore[no-untyped-call]


async def _handle_generic_request(_message: cl.Message) -> None:
    """Handle generic user request.

    Provides help information and available commands.

    Args:
        _message: Chat message with generic content
    """
    help_msg = """
# Available Commands

## Workflow Management:
- **"start workflow"** - Begin a new multi-tier agent workflow
- **"check status"** - View current workflow progress
- **"approve"** - Approve pending workflow decision
- **"reject"** - Reject pending workflow decision

## Information:
- **"budget"** - View tokens and cost used and remaining
- **"help"** - Show this help message

## Example Requests:
- "Start a new workflow to create a FastAPI endpoint"
- "Check the status of my current workflow"
- "Approve"
- "Show me the budget"

What would you like to do?
"""

    await cl.Message(content=help_msg).send()  # type: ignore[no-untyped-call]


@cl.on_chat_end
async def on_chat_end() -> None:
    """Handle chat session termination.

    Cleans up session state and logs session metrics.
    """
    session_id = cl.user_session.get("session_id")  # type: ignore[no-untyped-call]
    workflow_id = cl.user_session.get("workflow_id")  # type: ignore[no-untyped-call]

    logger.info(
        "Chainlit session ended",
        extra={
            "session_id": session_id,
            "workflow_id": workflow_id,
        },
    )


# Chainlit 2.x auto-manages app instance via decorators - no explicit app = cl.App() needed
