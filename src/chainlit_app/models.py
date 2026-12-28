"""Let a chat user pick the models and, in playground mode, pay with their own key."""

from __future__ import annotations

import chainlit as cl
from chainlit.input_widget import InputWidget, Select

from src.api.controllers import ControllerFactory, shared_budget_guard
from src.chainlit_app.access import KEY_NAME
from src.config import settings
from src.llm import catalog, openrouter_account
from src.llm.base_client import BaseLLMClient
from src.llm.factory import create_llm_client
from src.llm.openrouter_client import OpenRouterClient
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.factory import build_controller


def _provider() -> str:
    # Playground users bring an OpenRouter key.
    return "openrouter" if settings.playground_mode else settings.primary_llm_provider


def provider_name() -> str:
    """Return who charges for this chat's workflows."""
    return catalog.PROVIDERS[_provider()].label


def _default_models() -> tuple[str, str]:
    provider = _provider()
    return (
        catalog.default_model(settings, provider, for_code=False),
        catalog.default_model(settings, provider, for_code=True),
    )


async def _model_items() -> dict[str, str]:
    if prices := catalog.PROVIDERS[_provider()].prices:
        return {
            f"{model} (${price_in:.2f} / ${price_out:.2f})": model
            for model, (price_in, price_out) in prices.items()
        }
    items: dict[str, str] = {}
    for model in await openrouter_account.fetch_models():
        # Two models can share a name. The ID tells them apart.
        label = model.label
        items[f"{label} [{model.id}]" if label in items else label] = model.id
    return items


async def offer_models() -> None:
    """Show the model choices in the chat's settings panel."""
    items = await _model_items()
    default, code_default = _default_models()
    for model in (code_default, default):
        if model not in items.values():
            items = {model: model, **items}
    choices: list[InputWidget] = [
        Select(
            id="model",
            label="Model for planning, review and documents",
            items=items,
            initial_value=default,
        ),
        Select(
            id="code_model",
            label="Model for writing code and tests",
            items=items,
            initial_value=code_default,
        ),
    ]
    await cl.ChatSettings(choices).send()  # type: ignore[no-untyped-call]


def chosen_models() -> tuple[str, str]:
    """Return this chat's models: for most agents, and for those that write code."""
    chosen = cl.user_session.get("chat_settings")  # type: ignore[no-untyped-call]
    chosen = chosen if isinstance(chosen, dict) else {}
    default, code_default = _default_models()
    return chosen.get("model") or default, chosen.get("code_model") or code_default


def _own_key() -> str:
    env = cl.user_session.get("env")  # type: ignore[no-untyped-call]
    return str(env.get(KEY_NAME, "")).strip() if isinstance(env, dict) else ""


async def key_problem() -> str | None:
    """Return why this user cannot start a workflow, or ``None`` if they can."""
    if not settings.playground_mode:
        return None
    return await openrouter_account.key_problem(_own_key())


def controller_factory() -> ControllerFactory:
    """Build this chat's next workflow with its models and the right key.

    In playground mode only the user's key is used. There is no fallback, because
    that would spend the owner's money, and the budget is not shared.
    """
    model, code_model = chosen_models()
    if settings.playground_mode:
        key, guard = _own_key(), BudgetGuard()

        def client(name: str, for_code: bool = False) -> BaseLLMClient:  # noqa: ARG001
            return OpenRouterClient(settings, default_model=name, api_key=key)

    else:
        guard = shared_budget_guard()

        def client(name: str, for_code: bool = False) -> BaseLLMClient:
            return create_llm_client(settings, model=name, for_code=for_code)

    return lambda workflow_id: build_controller(
        settings,
        workflow_id,
        llm_client=client(model),
        budget_guard=guard,
        code_llm_client=client(code_model, for_code=True),
    )
