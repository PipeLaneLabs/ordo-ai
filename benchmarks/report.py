"""Write docs/results.md from the measured results: ``python -m benchmarks.report``."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from statistics import median
from typing import TypedDict

from benchmarks.tasks import NEW_TASKS, SETUPS, TASKS, Setup, Task

# One file for each measured version
RESULTS = Path(__file__).parent / "results"
PAGE = Path(__file__).parents[1] / "docs" / "results.md"


_METHOD = """\
## How it was measured

- Each task is a fixed request, in [tasks.py](../benchmarks/tasks.py). The agents got \
nothing else.
- A run **worked** if it passed all 14 stages, and its code then passed our own \
[checks](../benchmarks/judges/). The agents never see these checks.
- **Rejections** are the times that a check sent work back.
- A script approved the two steps where a person decides, without a look at the work.
- A run stopped if it cost more than ${run_limit:.2f}.
- Every run counts, with one exception: if Google was overloaded, or a limit of the key was \
reached, the run says nothing about the agents. It is repeated, and this page says how often that happened.
- These are few runs on small tasks. They show what to expect, not an exact rate.

To repeat it, which costs money: `python -m benchmarks.run --limit-usd 4`. The raw \
numbers of every measurement are in [results](../benchmarks/results/).
"""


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
    # Whether these are the tasks that the agents were never improved on
    new_tasks: bool
    limit_usd: float
    run_limit_usd: float
    spent_usd: float
    # What changed in the app since the measurement before it
    changes: list[str]
    # What a person found in the logs of the runs that did not work
    findings: list[str]
    runs: list[Result]
    # Runs that ended because the model's provider did not answer; each is repeated
    outages: list[Result]


def worked(run: Result) -> bool:
    """Return whether a person would have got a finished and correct product."""
    return run["finished"] and run["correct"]


def load() -> list[Results]:
    """Return all measurements, the newest first."""
    found = [json.loads(path.read_text("utf-8")) for path in RESULTS.glob("*.json")]
    # A later release has the higher number: "alpha.9" comes before "alpha.10".
    return sorted(
        found,
        key=lambda r: (r["date"], [int(n) for n in re.findall(r"\d+", r["version"])]),
        reverse=True,
    )


def render(measured: list[Results]) -> str:
    """Return the page: the newest results in full, and the earlier ones in short."""
    # Until a run counts, there is nothing to show.
    unseen = [r for r in measured if r["new_tasks"] and r["runs"]]
    results, *earlier = [r for r in measured if not r["new_tasks"]]
    runs = results["runs"]
    lines = [
        "# Results",
        "",
        f"**{_share(runs)} runs gave a finished and correct product.** Measured on "
        f"{results['date']} with version `{results['version']}`: {len(runs)} runs, for "
        f"${results['spent_usd']:.2f} in total.",
        "",
        *(line for new in unseen for line in _unseen(new)),
        *_history(results, earlier),
        "## By models",
        "",
        "| Models | Worked | Finished, but wrong | Typical cost | Typical time |",
        "|---|---|---|---|---|",
        *(_setup_row(setup.name, runs) for setup in SETUPS),
        "",
        *(_models(setup) for setup in SETUPS),
        "",
        "Typical means the median. The cost is Google's list price for the tokens used.",
        "",
        "## By task",
        "",
        "| Task | " + " | ".join(setup.name for setup in SETUPS) + " |",
        "|---|" + "---|" * len(SETUPS),
        *(_task_row(task, runs) for task in TASKS),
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
        _METHOD.format(run_limit=results["run_limit_usd"]),
    ]
    return "\n".join(lines)


def _models(setup: Setup) -> str:
    if setup.model == setup.code_model:
        return f"- **{setup.name}:** `{setup.model}` for every agent."
    return (
        f"- **{setup.name}:** `{setup.model}` plans; `{setup.code_model}` writes and "
        "judges code."
    )


def _task_row(task: Task, runs: list[Result]) -> str:
    shares = (_share(_only(runs, task=task.name, setup=s.name)) for s in SETUPS)
    return f"| {task.title} | {' | '.join(shares)} |"


def _unseen(results: Results) -> list[str]:
    runs = results["runs"]
    return [
        "## On new tasks",
        "",
        f"**{_share(runs)} runs worked** on tasks that the agents were never improved "
        f"on. Measured on {results['date']} with version `{results['version']}`, for "
        f"${results['spent_usd']:.2f} in total.",
        "",
        "| Task | Models | Result | Rejections | Time | Cost |",
        "|---|---|---|---|---|---|",
        *(_run_row(run) for run in sorted(runs, key=_order)),
        "",
        *(f"- {finding}" for finding in results["findings"]),
        *_outages(results),
        "",
        "Everything below is about the first three tasks.",
        "",
    ]


def _outages(results: Results) -> list[str]:
    count = len(results["outages"])
    if not count:
        return []
    what = "1 more run" if count == 1 else f"{count} more runs"
    return [
        f"- {what} ended because Google was overloaded or a limit of the key was reached. Not counted."
    ]


def _history(results: Results, earlier: list[Results]) -> list[str]:
    if not earlier:
        return []
    names = [setup.name for setup in SETUPS]
    return [
        "## Over time",
        "",
        "| Version | Worked | " + " | ".join(names) + " | Total cost |",
        "|---|---|" + "---|" * len(names) + "---|",
        *(
            f"| `{r['version']}` | {_share(r['runs'])} | "
            + " | ".join(_share(_only(r["runs"], setup=name)) for name in names)
            + f" | ${r['spent_usd']:.2f} |"
            for r in (results, *earlier)
        ),
        "",
        "What changed in the app since the measurement before:",
        "",
        *(f"- {change}" for change in results["changes"]),
        "",
        "These changes answer what went wrong on the same tasks. Expect less on others.",
        "",
    ]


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
    title = next(t.title for t in (*TASKS, *NEW_TASKS) if t.name == run["task"])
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
    tasks, setups = [t.name for t in (*TASKS, *NEW_TASKS)], [s.name for s in SETUPS]
    return tasks.index(run["task"]), setups.index(run["setup"]), run["attempt"]


def _time(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}m {rest:02}s"


if __name__ == "__main__":
    PAGE.write_text(render(load()), "utf-8")
