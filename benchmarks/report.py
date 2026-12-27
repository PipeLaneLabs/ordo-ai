"""Write docs/results.md from the measured results: ``python -m benchmarks.report``."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from statistics import median
from typing import TypedDict

from benchmarks.tasks import SETUPS, TASKS

RESULTS = Path(__file__).parent / "results.json"
PAGE = Path(__file__).parents[1] / "docs" / "results.md"


class Result(TypedDict):
    """What one run did. ``correct`` comes from the checks, not from the agents."""

    task: str
    setup: str
    attempt: int
    finished: bool
    correct: bool
    stopped_at: str
    reason: str
    checks: str
    rejections: int
    seconds: int
    tokens: int
    cost_usd: float


class Results(TypedDict):
    """Everything measured under one spending limit."""

    date: str
    version: str
    limit_usd: float
    run_limit_usd: float
    spent_usd: float
    # What a person found in the logs of the runs that did not work
    findings: list[str]
    runs: list[Result]


def worked(run: Result) -> bool:
    """Return whether a person would have got a finished and correct product."""
    return run["finished"] and run["correct"]


def render(results: Results) -> str:
    """Return the page for these results."""
    runs = results["runs"]
    lines = [
        "# Results",
        "",
        f"**{_share(runs)} runs gave a finished and correct product.** Measured on "
        f"{results['date']} with version `{results['version']}`: {len(runs)} runs, for "
        f"${results['spent_usd']:.2f} in total.",
        "",
        "## By models",
        "",
        "| Models | Worked | Finished, but wrong | Typical cost | Typical time |",
        "|---|---|---|---|---|",
        *(_setup_row(setup.name, runs) for setup in SETUPS),
        "",
        *(
            f"- **{s.name}:** "
            + (
                f"`{s.model}` for every agent."
                if s.model == s.code_model
                else f"`{s.model}` plans; `{s.code_model}` writes and judges code."
            )
            for s in SETUPS
        ),
        "",
        "Typical means the median. The cost is Google's list price for the tokens used.",
        "",
        "## By task",
        "",
        "| Task | " + " | ".join(setup.name for setup in SETUPS) + " |",
        "|---|" + "---|" * len(SETUPS),
        *(
            f"| {task.title} | "
            + " | ".join(
                _share(_only(runs, task=task.name, setup=setup.name))
                for setup in SETUPS
            )
            + " |"
            for task in TASKS
        ),
        "",
        "## Every run",
        "",
        "| Task | Models | Result | Rejections | Time | Cost |",
        "|---|---|---|---|---|---|",
        *(_run_row(run) for run in sorted(runs, key=_order)),
        "",
        "## What went wrong",
        "",
        *(f"- {finding}" for finding in results["findings"]),
        "",
        "## How it was measured",
        "",
        "- Each task is a fixed request, in [tasks.py](../benchmarks/tasks.py). The "
        "agents got nothing else.",
        "- A run **worked** if it passed all 14 stages, and its code then passed our own "
        "[checks](../benchmarks/judges/). The agents never see these checks.",
        "- **Rejections** are the times that a check sent work back.",
        "- A script approved the two steps where a person decides, without a look at "
        "the work.",
        f"- A run stopped if it cost more than ${results['run_limit_usd']:.2f}.",
        "- Every run counts, and none was repeated because it failed.",
        "- These are few runs on small tasks. They show what to expect, not an exact "
        "rate.",
        "",
        "To repeat it, which costs money: `python -m benchmarks.run --limit-usd 4`. The "
        "raw numbers are in [results.json](../benchmarks/results.json).",
        "",
    ]
    return "\n".join(lines)


def _only(runs: Iterable[Result], *, setup: str, task: str = "") -> list[Result]:
    return [r for r in runs if r["setup"] == setup and task in ("", r["task"])]


def _share(runs: list[Result]) -> str:
    return f"{sum(map(worked, runs))} of {len(runs)}" if runs else "not run"


def _setup_row(name: str, all_runs: list[Result]) -> str:
    runs = _only(all_runs, setup=name)
    if not runs:
        return f"| {name} | not run | | | |"
    wrong = sum(run["finished"] and not run["correct"] for run in runs)
    cost = median(run["cost_usd"] for run in runs)
    seconds = median(run["seconds"] for run in runs)
    return f"| {name} | {_share(runs)} | {wrong} | ${cost:.2f} | {_time(seconds)} |"


def _run_row(run: Result) -> str:
    title = next(task.title for task in TASKS if task.name == run["task"])
    if worked(run):
        result = f"Worked ({run['checks']})"
    elif run["finished"]:
        result = f"**Finished, but wrong** ({run['checks']})"
    else:
        result = f"**Stopped** at {run['stopped_at']}: {run['reason']}"
    return (
        f"| {title} | {run['setup']} | {result.replace('|', '/')} | {run['rejections']} "
        f"| {_time(run['seconds'])} | ${run['cost_usd']:.2f} |"
    )


def _order(run: Result) -> tuple[int, int, int]:
    tasks, setups = [t.name for t in TASKS], [s.name for s in SETUPS]
    return tasks.index(run["task"]), setups.index(run["setup"]), run["attempt"]


def _time(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}m {rest:02}s"


if __name__ == "__main__":
    PAGE.write_text(render(json.loads(RESULTS.read_text("utf-8"))), "utf-8")
