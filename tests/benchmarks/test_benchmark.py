"""The spending limit, the runner with scripted replies, and the published page."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from benchmarks import wallet as wallet_module
from benchmarks.report import PAGE, Result, Results, load, render
from benchmarks.run import benchmark
from benchmarks.tasks import NEW_TASKS, SETUPS, TASKS
from benchmarks.wallet import MeteredClient, Wallet
from src.demo import ScriptedLLM
from src.exceptions import BudgetExhaustedError, LLMProviderError
from src.llm.base_client import LLMResponse
from src.llm.google_client import GoogleClient
from tests.mocks.scripted_agents import make_settings

MODEL = "gemini-3.8-flash"


def reply(cost_usd: float) -> LLMResponse:
    return LLMResponse(
        content="ok",
        model=MODEL,
        tokens_used=2,
        tokens_prompt=1,
        tokens_completion=1,
        cost_usd=cost_usd,
        latency_ms=1,
        provider="google",
        finish_reason="stop",
    )


def metered(
    monkeypatch: pytest.MonkeyPatch, wallet: Wallet, answers: list[Any]
) -> MeteredClient:
    """Answer each request to Google from a list."""
    client = GoogleClient(make_settings(), default_model=MODEL)

    async def generate(*_args: object, **_kwargs: object) -> LLMResponse:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise LLMProviderError("failed after 1 retries") from answer
        assert isinstance(answer, LLMResponse)
        return answer

    monkeypatch.setattr(client, "generate", generate)
    monkeypatch.setattr(wallet_module, "_WAITS", (0, 0, None))
    return MeteredClient(client, wallet)


async def test_only_the_real_price_stays_spent(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[float] = []
    wallet = Wallet(1.0, 0.25, saved.append)
    await metered(monkeypatch, wallet, [reply(0.01)]).generate("hi", max_tokens=8000)
    assert wallet.spent_usd == pytest.approx(0.26)
    assert saved[0] > 0.30  # The highest price was set aside before the call


async def test_a_call_that_could_break_the_limit_is_not_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = [reply(0.0)]
    wallet = Wallet(0.05)
    with pytest.raises(BudgetExhaustedError):
        await metered(monkeypatch, wallet, answers).generate("hi", max_tokens=8000)
    assert len(answers) == 1
    assert wallet.spent_usd == 0


async def test_a_refused_call_is_free_and_a_lost_one_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    busy = LLMProviderError("busy", details={"status_code": 503})
    lost = LLMProviderError("the connection broke")
    wallet = Wallet(1.0)
    client = metered(monkeypatch, wallet, [busy, lost, reply(0.01)])
    await client.generate("hi", max_tokens=8000)
    highest = client.calculate_cost(1, 8000)
    assert wallet.spent_usd == pytest.approx(highest + 0.01)


async def test_a_bad_key_is_not_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    refused = LLMProviderError("no", details={"status_code": 401})
    answers = [refused, reply(0.0)]
    with pytest.raises(LLMProviderError, match="no"):
        await metered(monkeypatch, Wallet(1.0), answers).generate("hi")
    assert len(answers) == 1


async def test_an_interrupted_benchmark_does_only_the_rest(tmp_path: Path) -> None:
    """The real pipeline with scripted replies, which build the wrong package."""
    path = tmp_path / "results.json"

    async def go(limit_usd: float) -> Results:
        return await benchmark(path, tmp_path, limit_usd, 1, 3, demo=True)

    everything = await go(4.0)
    assert len(everything["runs"]) == len(TASKS) * len(SETUPS)
    assert all(run["finished"] and not run["correct"] for run in everything["runs"])
    assert everything["runs"][0]["rejections"] == 1

    kept = everything["runs"][1:]
    path.write_text(json.dumps({**everything, "runs": kept}))
    assert (await go(0.1))["runs"] == kept  # Too little money to start one
    again = await go(4.0)
    assert again["runs"][:-1] == kept
    assert again["runs"][-1]["task"] == everything["runs"][0]["task"]


async def test_an_outage_is_kept_apart_and_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "results.json"

    async def go() -> Results:
        return await benchmark(path, tmp_path, 4.0, 1, 3, demo=True, new_tasks=True)

    async def silent(*_: object, **__: object) -> LLMResponse:
        raise LLMProviderError("busy", provider="google", details={"status_code": 503})

    with monkeypatch.context() as patched:
        patched.setattr(ScriptedLLM, "generate", silent)
        results = await go()
    assert results["runs"] == []
    assert len(results["outages"]) == len(NEW_TASKS)
    assert "the model is busy" in results["outages"][0]["reason"]

    results = await go()
    assert len(results["runs"]) == len(results["outages"]) == len(NEW_TASKS)


def make_run(**changes: Any) -> Result:
    run = Result(
        task="slugs",
        setup=SETUPS[0].name,
        attempt=1,
        finished=True,
        correct=True,
        stopped_at="",
        reason="",
        checks="12 passed",
        rejections=0,
        seconds=100,
        tokens=1,
        cost_usd=0.2,
    )
    run.update(changes)  # type: ignore[typeddict-item]
    return run


def test_the_page_hides_no_failure() -> None:
    stopped = {"finished": False, "stopped_at": "quality", "reason": "a | b"}
    runs = [
        make_run(),
        make_run(attempt=2, correct=False, checks="1 failed"),
        make_run(task="fairsplit", **stopped),
    ]
    old = Results(
        date="2026-12-26",
        version="v1",
        new_tasks=False,
        limit_usd=4,
        run_limit_usd=0.6,
        spent_usd=0.2,
        changes=[],
        findings=[],
        runs=[make_run(correct=False)],
        outages=[],
    )
    new = Results(
        date="2026-12-26",
        version="v2",
        new_tasks=False,
        limit_usd=4,
        run_limit_usd=0.6,
        spent_usd=0.61,
        changes=["The agents read the request."],
        findings=["The agents forgot the date."],
        runs=runs,
        outages=[],
    )
    unseen = Results(
        date="2026-12-26",
        version="v2",
        new_tasks=True,
        limit_usd=4,
        run_limit_usd=0.6,
        spent_usd=0.2,
        changes=[],
        findings=["The calculator forgot the brackets."],
        runs=[make_run(task="calc", correct=False, checks="2 failed")],
        outages=[make_run(task="calc", finished=False, correct=False)],
    )
    page = render([unseen, new, old])
    assert "**1 of 3 runs gave a finished and correct product.**" in page
    assert f"| {SETUPS[0].name} | 1 of 3 | 1 | $0.20 | 1m 40s |" in page
    assert "**Finished, but wrong** (1 failed)" in page
    assert "**Stopped** at quality: a / b" in page
    assert f"| {SETUPS[1].name} | not run |" in page
    assert "- The agents forgot the date." in page
    assert "| `v1` | 0 of 1 | 0 of 1 | not run | $0.20 |" in page
    assert "- The agents read the request." in page
    assert "**0 of 1 runs worked** on tasks that the agents were never improved" in page
    assert "| Calculator | " in page
    assert "- The calculator forgot the brackets." in page
    assert "- 1 more run ended because Google's service did not answer." in page


def test_the_published_page_matches_the_numbers() -> None:
    assert PAGE.read_text("utf-8") == render(load())
