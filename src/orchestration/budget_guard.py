"""Stop a model call before it goes over the limits for tokens and money."""

from __future__ import annotations

import structlog

from src.config import settings
from src.exceptions import BudgetExhaustedError
from src.orchestration.state import WorkflowState

logger = structlog.get_logger()


class BudgetGuard:
    """Hold the limits of a workflow, and the monthly limit across workflows.

    Attributes:
        current_month_used_usd: What the calls of this month have cost. The API sets it
            from the saved runs when it starts.
    """

    def __init__(
        self,
        max_tokens_per_workflow: int | None = None,
        max_monthly_budget_usd: float | None = None,
        alert_threshold_pct: float | None = None,
    ) -> None:
        """Create a guard; each limit that is not given comes from the settings."""
        self.max_tokens_per_workflow = (
            max_tokens_per_workflow or settings.max_tokens_per_workflow
        )
        self.max_monthly_budget_usd = (
            max_monthly_budget_usd or settings.max_monthly_budget_usd
        )
        self.alert_threshold_pct = (
            alert_threshold_pct or settings.budget_alert_threshold_pct
        )
        self.current_month_used_usd = 0.0

    def reserve_budget(
        self,
        operation_name: str,
        estimated_tokens: int,
        estimated_cost_usd: float,
        workflow_state: WorkflowState,
    ) -> None:
        """Check that a model call fits, and log a warning when a limit is near.

        Raises:
            BudgetExhaustedError: If the call could go over a limit.
        """
        used_tokens = workflow_state["budget_used_tokens"]
        used_usd = workflow_state["budget_used_usd"]
        month_usd = self.current_month_used_usd
        if estimated_tokens > workflow_state["budget_remaining_tokens"]:
            raise BudgetExhaustedError(
                used=used_tokens,
                limit=self.max_tokens_per_workflow,
                budget_type="tokens",
            )
        if estimated_cost_usd > workflow_state["budget_remaining_usd"]:
            raise BudgetExhaustedError(
                used=used_usd, limit=self.max_monthly_budget_usd, budget_type="USD"
            )
        if month_usd + estimated_cost_usd > self.max_monthly_budget_usd:
            raise BudgetExhaustedError(
                used=month_usd,
                limit=self.max_monthly_budget_usd,
                budget_type="monthly USD",
            )
        self._warn_near_a_limit(
            operation_name,
            workflow_state["workflow_id"],
            tokens=(used_tokens + estimated_tokens) / self.max_tokens_per_workflow,
            usd=(month_usd + estimated_cost_usd) / self.max_monthly_budget_usd,
        )

    def record_usage(
        self,
        operation_name: str,
        tokens_used: int,
        cost_usd: float,
        workflow_state: WorkflowState,
    ) -> None:
        """Count what a model call really cost towards the month."""
        self.current_month_used_usd += cost_usd
        logger.info(
            "budget_usage_recorded",
            workflow_id=workflow_state["workflow_id"],
            operation=operation_name,
            tokens=tokens_used,
            cost_usd=cost_usd,
            month_cost_usd=self.current_month_used_usd,
        )

    def _warn_near_a_limit(
        self, operation: str, workflow_id: str, **used: float
    ) -> None:
        for budget, share in used.items():
            if share * 100 >= self.alert_threshold_pct:
                logger.warning(
                    "budget_threshold_warning",
                    workflow_id=workflow_id,
                    operation=operation,
                    budget=budget,
                    used_pct=round(share * 100, 1),
                )
