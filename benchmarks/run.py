"""Try every task with every setup: ``python -m benchmarks.run --limit-usd 4``.

This costs money, unless ``--demo`` uses scripted replies. An interrupted benchmark
goes on where it stopped, under the same limit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from itertools import product
from pathlib import Path

import structlog

from benchmarks.report import RESULTS, Result, Results
from benchmarks.tasks import NEW_TASKS, SETUPS, TASKS, Setup, Task
from benchmarks.wallet import MeteredClient, Wallet
from src import __version__
from src.api.schemas import EventKind, RunResponse, WorkflowStatus
from src.api.workflow_service import PROVIDER_SILENT, WorkflowService
from src.config import Settings, settings
from src.demo import ScriptedLLM
from src.llm.base_client import BaseLLMClient
from src.llm.google_client import GoogleClient
from src.orchestration.budget_guard import BudgetGuard
from src.orchestration.controller import OrchestrationController
from src.orchestration.factory import build_controller
from src.storage.workspace import Workspace

# No run may spend the share of the others. The last call can go a little over it.
RUN_LIMIT_USD = 0.60
_RUN_RESERVE_USD = 0.80
_JUDGE_SECONDS = 90


async def judge(task: Task, built: Path, folder: Path) -> tuple[bool, str]:
    """Run our checks on the built package, away from everything else it brought.

    Args:
        task: Names the checks.
        built: The workspace of the run.
        folder: Where the checks run; it must not exist yet.

    Returns:
        Whether all checks passed, and pytest's summary of them.
    """
    workspace = Workspace.create(folder)
    if (built / "src").is_dir():
        shutil.copytree(built / "src", folder / "src")
    shutil.copy(task.judge, folder / "test_judge.py")
    command = [sys.executable, "-m", "pytest", "-q", "--tb=line", "test_judge.py"]
    result = await workspace.run(
        [*command, "-p", "no:cacheprovider"],
        import_src=True,
        timeout_seconds=_JUDGE_SECONDS,
    )
    (folder / "output.txt").write_text(result["stdout"] + result["stderr"], "utf-8")
    if result["return_code"] == -1:
        return False, "the checks did not finish"
    lines = (result["stdout"] or result["stderr"]).strip().splitlines()
    summary = lines[-1].strip("= ").split(" in ")[0] if lines else "no output"
    return result["return_code"] == 0, summary


def summarise(
    task: Task, setup: Setup, number: int, run: RunResponse, verdict: tuple[bool, str]
) -> Result:
    """Take from a run what the results need."""
    finished = run.status is WorkflowStatus.COMPLETED
    stage, reason = ("", "") if finished else _why_stopped(run)
    end = run.completed_at or run.updated_at
    return Result(
        task=task.name,
        setup=setup.name,
        attempt=number,
        finished=finished,
        correct=verdict[0],
        stopped_at=stage,
        reason=reason,
        checks=verdict[1],
        rejections=sum(event.kind is EventKind.REJECTED for event in run.events),
        seconds=round((end - run.created_at).total_seconds()),
        tokens=run.budget_used_tokens,
        cost_usd=round(run.budget_used_cost, 4),
    )


def _why_stopped(run: RunResponse) -> tuple[str, str]:
    """Return the stage at which a run stopped, and the reason."""
    passed = {EventKind.PASSED, EventKind.APPROVED, EventKind.APPROVAL_NEEDED}
    last = next((e for e in reversed(run.events) if e.kind not in passed), None)
    issue = last.issues[0] if last and last.issues else "unknown"
    # "tier_3_static_analysis" reads as "static analysis"
    stage = last.stage.split("_", 2)[-1].replace("_", " ") if last else "unknown"
    return stage, _short(run.failure or issue)


def _short(reason: str) -> str:
    """Keep what failed and why: the first line, and the last if there are more."""
    lines = [line.strip() for line in reason.strip().splitlines() if line.strip()]
    text = " ".join(dict.fromkeys((lines[0], lines[-1].removeprefix("E "))))
    return " ".join(text.split())[:200]


async def attempt(
    task: Task, setup: Setup, number: int, folder: Path, wallet: Wallet, *, demo: bool
) -> Result:
    """Let the agents build the task once, approve every gate, then judge the code."""
    chosen: Settings = settings.model_copy(
        update={"workspace_dir": str(folder), "max_monthly_budget_usd": RUN_LIMIT_USD}
    )

    def client(model: str) -> BaseLLMClient:
        if demo:
            return ScriptedLLM()
        return MeteredClient(GoogleClient(chosen, default_model=model), wallet)

    def controller(workflow_id: str) -> OrchestrationController:
        return build_controller(
            chosen,
            workflow_id,
            llm_client=client(setup.model),
            code_llm_client=client(setup.code_model),
            budget_guard=BudgetGuard(max_monthly_budget_usd=RUN_LIMIT_USD),
        )

    service = WorkflowService(chosen, controller)
    run_id = service.start(
        task.request, models=(setup.model, setup.code_model)
    ).workflow_id
    while (status := service.get(run_id)).completed_at is None:
        if status.status is WorkflowStatus.APPROVAL_NEEDED:
            service.decide(run_id, approve=True)
        await asyncio.sleep(0.2)
    run = service.run(run_id)
    logs = [service.log_text(run_id, e.number) for e in service.logs(run_id)]
    (folder / "log.json").write_text(
        json.dumps(
            {
                "run": run.model_dump(mode="json"),
                "texts": [text.model_dump(mode="json") for text in logs],
            },
            ensure_ascii=False,
        ),
        "utf-8",
    )
    verdict = await judge(task, folder / str(run_id), folder / "judged")
    return summarise(task, setup, number, run, verdict)


async def benchmark(
    path: Path,
    folder: Path,
    limit_usd: float,
    repeat: int,
    parallel: int,
    *,
    demo: bool,
    new_tasks: bool = False,
) -> Results:
    """Do every run that ``path`` does not hold yet, and save it after each one."""
    results = _results(path, limit_usd, new_tasks=new_tasks)

    def save(spent_usd: float) -> None:
        results["spent_usd"] = round(spent_usd, 4)
        path.write_text(json.dumps(results, indent=2, ensure_ascii=False), "utf-8")

    wallet = Wallet(limit_usd, results["spent_usd"], save)
    held = [0.0]
    slots = asyncio.Semaphore(parallel)
    done = {(r["task"], r["setup"], r["attempt"]) for r in results["runs"]}

    async def one(task: Task, setup: Setup, number: int) -> None:
        name = f"{task.name} | {setup.name} | {number}"
        async with slots:
            # The other runs may need less than their share, so wait for them first.
            while wallet.spent_usd + held[0] + _RUN_RESERVE_USD > limit_usd:
                if held[0] > 0:
                    await asyncio.sleep(1)
                    continue
                _say(f"{name}: not started, too little is left of the limit")
                return
            held[0] += _RUN_RESERVE_USD
            place = folder / f"{task.name}-{SETUPS.index(setup)}-{number}"
            if place.exists():  # An interrupted try; its cost is in the sum
                shutil.move(place, f"{place}-{datetime.now(UTC):%H%M%S}")
            place.mkdir(parents=True)
            try:
                result = await attempt(task, setup, number, place, wallet, demo=demo)
            finally:
                held[0] -= _RUN_RESERVE_USD
            # An outage says nothing about the agents, so the next start repeats it.
            outage = result["reason"].startswith(PROVIDER_SILENT)
            results["outages" if outage else "runs"].append(result)
            save(wallet.spent_usd)
            _say(f"{name}: {result} | total ${wallet.spent_usd:.3f}")

    # Attempts come first, so that a limit leaves each task and setup some runs.
    await asyncio.gather(
        *(
            one(task, setup, number)
            for number, task, setup in product(
                range(1, repeat + 1),
                NEW_TASKS if new_tasks else TASKS,
                # Only the default models: the others are known to be weaker
                SETUPS[:1] if new_tasks else SETUPS,
            )
            if (task.name, setup.name, number) not in done
        )
    )
    return results


def _results(path: Path, limit_usd: float, *, new_tasks: bool) -> Results:
    """Return the results so far, or an empty list of runs."""
    if path.exists():
        results: Results = json.loads(path.read_text("utf-8"))
        return results
    return Results(
        date=f"{datetime.now(UTC):%Y-%m-%d}",
        version=_version(),
        new_tasks=new_tasks,
        limit_usd=limit_usd,
        run_limit_usd=RUN_LIMIT_USD,
        spent_usd=0.0,
        changes=[],
        findings=[],
        runs=[],
        outages=[],
    )


def _version() -> str:
    """Name the measured code as Git does: its newest tag, or its commit."""
    command = ["git", "describe", "--tags", "--always"]
    described = subprocess.run(  # noqa: S603
        command, cwd=Path(__file__).parent, capture_output=True, text=True, check=False
    )
    return described.stdout.strip() or __version__


def _say(text: str) -> None:
    print(text, flush=True)  # noqa: T201


def main() -> None:
    """Parse the arguments and run the benchmark."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--limit-usd", type=float, required=True)
    parser.add_argument("--repeat", type=int, default=2, help="Runs of each pair")
    parser.add_argument("--parallel", type=int, default=3)
    parser.add_argument(
        "--results",
        type=Path,
        help="Goes on with this file if it exists (default: one for this version)",
    )
    parser.add_argument(
        "--folder", type=Path, default=Path("generated_artifacts/benchmark")
    )
    parser.add_argument("--demo", action="store_true", help="Scripted replies, free")
    parser.add_argument(
        "--new-tasks", action="store_true", help="The tasks the agents never saw"
    )
    args = parser.parse_args()
    name = f"{_version()}{'-new-tasks' if args.new_tasks else ''}.json"
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL)
    )
    asyncio.run(
        benchmark(
            args.results or RESULTS / name,
            args.folder,
            args.limit_usd,
            args.repeat,
            args.parallel,
            demo=args.demo,
            new_tasks=args.new_tasks,
        )
    )


if __name__ == "__main__":
    main()
