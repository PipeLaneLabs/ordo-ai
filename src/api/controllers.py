"""What runs a workflow: the chosen models, or the scripted demo."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import lru_cache

from src.config import settings
from src.demo import ScriptedLLM
from src.llm.factory import create_llm_client
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.controller import OrchestrationController
from src.orchestration.factory import build_controller

ControllerFactory = Callable[[str], OrchestrationController]


@lru_cache(maxsize=1)
def shared_budget_guard() -> BudgetGuard:
    """Return the guard that holds the monthly limit for the owner's keys."""
    return BudgetGuard()


def with_models(
    models: tuple[str, str], role_models: Mapping[str, str] | None = None
) -> ControllerFactory:
    """Return a factory for runs on these models, paid with the owner's keys.

    Args:
        models: The model for most agents, and the one for those that write code.
        role_models: Other models for single roles.
    """
    model, code_model = models
    return lambda workflow_id: build_controller(
        settings,
        workflow_id,
        llm_client=create_llm_client(settings, model=model),
        code_llm_client=create_llm_client(settings, model=code_model, for_code=True),
        role_llms={
            role: create_llm_client(settings, model=choice)
            for role, choice in (role_models or {}).items()
        },
        budget_guard=shared_budget_guard(),
    )


def demo_controller(workflow_id: str) -> OrchestrationController:
    """Build a run whose replies are scripted. Its tools and its gates are real."""
    return build_controller(
        settings, workflow_id, llm_client=ScriptedLLM(), budget_guard=BudgetGuard()
    )


def rebuild(
    *, demo: bool, models: tuple[str, str], role_models: Mapping[str, str]
) -> ControllerFactory:
    """Return the factory for a saved run, so that it goes on as it began."""
    return demo_controller if demo else with_models(models, role_models)
