"""No model call starts if it could go over a limit."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st
from structlog.testing import capture_logs

from src.exceptions import BudgetExhaustedError
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.state import WorkflowState, create_initial_state, update_budget

TOKENS = 1000
USD = 10.0


def make_state(tokens: int = TOKENS, usd: float = USD) -> WorkflowState:
    state = create_initial_state("wf", "Build it")
    state["budget_remaining_tokens"] = tokens
    state["budget_remaining_usd"] = usd
    return state


def make_guard(alert: float = 75.0) -> BudgetGuard:
    return BudgetGuard(TOKENS, USD, alert)


def test_a_call_may_use_exactly_what_is_left_and_no_more() -> None:
    guard, state = make_guard(), make_state(tokens=100, usd=1.0)

    guard.reserve_budget("call", 100, 1.0, state)

    with pytest.raises(BudgetExhaustedError) as tokens:
        guard.reserve_budget("call", 101, 0.0, state)
    with pytest.raises(BudgetExhaustedError) as money:
        guard.reserve_budget("call", 0, 1.01, state)
    assert (tokens.value.budget_type, money.value.budget_type) == ("tokens", "USD")


def test_the_month_counts_what_every_workflow_spent() -> None:
    guard = make_guard()
    guard.record_usage("call", 10, 9.5, make_state())

    guard.reserve_budget("call", 1, 0.5, make_state())
    with pytest.raises(BudgetExhaustedError) as error:
        guard.reserve_budget("call", 1, 0.51, make_state())
    assert error.value.budget_type == "monthly USD"


@pytest.mark.parametrize(
    ("tokens", "usd", "warned"),
    [(749, 0.0, []), (750, 0.0, ["tokens"]), (1, 7.5, ["usd"])],
)
def test_the_log_warns_from_the_threshold_on(
    tokens: int, usd: float, warned: list[str]
) -> None:
    with capture_logs() as logs:
        make_guard().reserve_budget("call", tokens, usd, make_state())
    assert [log["budget"] for log in logs] == warned


@given(calls=st.lists(st.tuples(st.integers(0, 600), st.floats(0, 6)), max_size=30))
def test_no_series_of_calls_goes_over_a_limit(calls: list[tuple[int, float]]) -> None:
    guard, state = make_guard(), make_state()
    for tokens, usd in calls:
        try:
            guard.reserve_budget("call", tokens, usd, state)
        except BudgetExhaustedError:
            continue
        guard.record_usage("call", tokens, usd, state)
        state = update_budget(state, tokens, usd)
    assert 0 <= state["budget_used_tokens"] <= TOKENS
    assert guard.current_month_used_usd <= USD + 1e-9
    assert state["budget_used_tokens"] + state["budget_remaining_tokens"] == TOKENS
    assert state["budget_used_usd"] == pytest.approx(guard.current_month_used_usd)
