"""Assemble a controller with its agents for one workflow."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import structlog

from src.agents.base_agent import BaseAgent
from src.agents.tier_0.deviation_handler import DeviationHandlerAgent
from src.agents.tier_1.requirements_strategy import RequirementsStrategyAgent
from src.agents.tier_1.solution_architect import SolutionArchitectAgent
from src.agents.tier_1.strategy_validator import StrategyValidatorAgent
from src.agents.tier_2.dependency_resolver import DependencyResolverAgent
from src.agents.tier_2.implementation_planner import ImplementationPlannerAgent
from src.agents.tier_2.infrastructure_setup import InfrastructureSetupAgent
from src.agents.tier_2.observability import ObservabilityAgent
from src.agents.tier_3.quality_engineer import QualityEngineerAgent
from src.agents.tier_3.software_engineer import SoftwareEngineerAgent
from src.agents.tier_3.static_analysis import StaticAnalysisAgent
from src.agents.tier_4.product_validator import ProductValidatorAgent
from src.agents.tier_4.security_validator import SecurityValidatorAgent
from src.agents.tier_5.deployment import DeploymentAgent
from src.agents.tier_5.documentation import DocumentationAgent
from src.config import Settings
from src.exceptions import ConfigurationError
from src.llm.base_client import BaseLLMClient
from src.llm.factory import create_llm_client
from src.observability.trace import Trace
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.controller import OrchestrationController
from src.orchestration.nodes import DEVIATION_NODE
from src.storage import sandbox
from src.storage.workspace import Workspace

logger = structlog.get_logger()

_AGENTS: dict[str, type[BaseAgent]] = {
    "tier_1_requirements": RequirementsStrategyAgent,
    "tier_1_validator": StrategyValidatorAgent,
    "tier_1_architect": SolutionArchitectAgent,
    "tier_2_planner": ImplementationPlannerAgent,
    "tier_2_dependencies": DependencyResolverAgent,
    "tier_2_infrastructure": InfrastructureSetupAgent,
    "tier_2_observability": ObservabilityAgent,
    "tier_3_engineer": SoftwareEngineerAgent,
    "tier_3_static_analysis": StaticAnalysisAgent,
    "tier_3_quality": QualityEngineerAgent,
    "tier_4_security": SecurityValidatorAgent,
    "tier_4_product": ProductValidatorAgent,
    "tier_5_docs": DocumentationAgent,
    "tier_5_deployment": DeploymentAgent,
    DEVIATION_NODE: DeviationHandlerAgent,
}

# Every role that asks a model, in the order of the work.
ROLES = tuple(_AGENTS)

# The roles that write code or judge work, which may use a stronger model.
CODE_ROLES = frozenset(
    {
        "tier_1_validator",
        "tier_3_engineer",
        "tier_3_quality",
        "tier_4_product",
        "tier_5_docs",
        DEVIATION_NODE,
    }
)


def require_sandbox(settings: Settings) -> None:
    """Make sure that generated code cannot leave its workspace.

    Raises:
        ConfigurationError: If the sandbox is required and cannot run here.
    """
    if settings.sandbox == "off":
        logger.warning("sandbox_off", risk="generated code can read files and connect")
    elif reason := sandbox.problem():
        raise ConfigurationError(
            "SANDBOX",
            f"generated code cannot run safely on this computer: {reason}. "
            "Use Docker or a codespace, or set SANDBOX=off if you accept the risk",
        )


def build_controller(
    settings: Settings,
    workflow_id: str,
    llm_client: BaseLLMClient | None = None,
    budget_guard: BudgetGuard | None = None,
    code_llm_client: BaseLLMClient | None = None,
    role_llms: Mapping[str, BaseLLMClient] | None = None,
) -> OrchestrationController:
    """Create a controller whose agents share one new workspace.

    Every workflow gets its own directory under ``settings.workspace_dir`` and its
    own agents, so concurrent workflows cannot touch each other's files.

    Args:
        settings: Application settings.
        workflow_id: Names the workspace directory.
        llm_client: Client for every agent (default: the configured providers).
        budget_guard: Shared guard, so the monthly limit spans workflows.
        code_llm_client: Client for the agents that write or judge code (default:
            ``llm_client``, or the configured code model).
        role_llms: Clients for single roles, which replace the two above.

    Raises:
        ConfigurationError: If the sandbox is required and cannot run here.
    """
    require_sandbox(settings)
    root = Path(settings.workspace_dir) / workflow_id
    workspace = Workspace.create(root)
    trace = Trace(lambda text: settings.hide_secrets(workspace.hide_root(text)))
    code_llm = (
        code_llm_client or llm_client or create_llm_client(settings, for_code=True)
    )
    llm = llm_client or create_llm_client(settings)
    guard = budget_guard or BudgetGuard()
    agents: dict[str, BaseAgent] = {}
    for node, agent in _AGENTS.items():
        recorder = trace.for_stage(node)
        agents[node] = agent(
            (role_llms or {}).get(node) or (code_llm if node in CODE_ROLES else llm),
            guard,
            settings,
            workspace=Workspace(
                root, recorder, sandboxed=settings.sandbox == "required"
            ),
            trace=recorder,
        )
    return OrchestrationController(settings, agents, trace=trace)
