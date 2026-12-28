# Results

**7 of 12 runs gave a finished and correct product.** Measured on 2026-12-27 with version `v1.1.0-alpha.17-1-g5adf2bc`: 12 runs, for $1.40 in total.

## On new tasks

**6 of 6 runs worked** on tasks that the agents were never improved on. Measured on 2026-12-28 with version `v1.1.0-alpha.18-1-g68c0852`, for $2.40 in total.

| Task | Models | Result | Rejections | Time | Cost |
|---|---|---|---|---|---|
| Calculator | Flash-Lite and Flash | Worked (29 passed) | 3 | 5m 11s | $0.54 |
| Calculator | Flash-Lite and Flash | Worked (29 passed) | 2 | 2m 39s | $0.28 |
| Free time | Flash-Lite and Flash | Worked (16 passed) | 1 | 2m 04s | $0.21 |
| Free time | Flash-Lite and Flash | Worked (16 passed) | 1 | 1m 49s | $0.19 |
| To-do list | Flash-Lite and Flash | Worked (9 passed) | 2 | 3m 06s | $0.30 |
| To-do list | Flash-Lite and Flash | Worked (9 passed) | 3 | 3m 46s | $0.38 |

- Every run repaired its own work: a check sent it back one to three times. The reasons were functions that were too complex, code that broke a lint rule, tests that failed and tests that covered too little.
- Only the default pair of models was measured on these tasks, with two runs each.
- 4 more runs ended because Google was overloaded or a limit of the key was reached. Not counted.

Everything below is about the first three tasks.

## Over time

| Version | Worked | Flash-Lite and Flash | Flash-Lite only | Total cost |
|---|---|---|---|---|
| `v1.1.0-alpha.17-1-g5adf2bc` | 7 of 12 | 6 of 6 | 1 of 6 | $1.40 |
| `v1.1.0-alpha.16` | 6 of 12 | 4 of 6 | 2 of 6 | $1.69 |

What changed in the app since the measurement before:

- The agent that checks the product must list every rule of the request, and name a test for each. The agents that write tests must also try impossible values and incomplete records.
- When an example in a guide fails, the agent sees the value that the code really returned. Before, it saw only that the example failed, and guessed again.
- The agents are told which libraries they can import.
- The agent that writes the tests sees the request itself, not only the requirements that another agent made from it.

These changes answer what went wrong on the same tasks. Expect less on others.

## By models

| Models | Worked | Finished, but wrong | Typical cost | Typical time |
|---|---|---|---|---|
| Flash-Lite and Flash | 6 of 6 | 0 | $0.18 | 1m 50s |
| Flash-Lite only | 1 of 6 | 1 | $0.04 | 0m 48s |

- **Flash-Lite and Flash:** `gemini-3.1-flash-lite` plans; `gemini-3.8-flash` writes and judges code.
- **Flash-Lite only:** `gemini-3.1-flash-lite` for every agent.

Typical means the median. The cost is Google's list price for the tokens used.

## By task

| Task | Flash-Lite and Flash | Flash-Lite only |
|---|---|---|
| URL slugs | 2 of 2 | 1 of 2 |
| Expense splitter | 2 of 2 | 0 of 2 |
| Sales report | 2 of 2 | 0 of 2 |

## Every run

| Task | Models | Result | Rejections | Time | Cost |
|---|---|---|---|---|---|
| URL slugs | Flash-Lite and Flash | Worked (12 passed) | 0 | 0m 59s | $0.09 |
| URL slugs | Flash-Lite and Flash | Worked (12 passed) | 0 | 1m 03s | $0.10 |
| URL slugs | Flash-Lite only | **Stopped** at quality: pytest failed: src/slugs/core.py:46: ValueError | 3 | 0m 46s | $0.04 |
| URL slugs | Flash-Lite only | Worked (12 passed) | 1 | 0m 40s | $0.03 |
| Expense splitter | Flash-Lite and Flash | Worked (12 passed) | 1 | 1m 59s | $0.19 |
| Expense splitter | Flash-Lite and Flash | Worked (12 passed) | 1 | 1m 42s | $0.17 |
| Expense splitter | Flash-Lite only | **Stopped** at quality: pytest failed: return solve(tuple(balances[p] for p in people)) | 7 | 1m 18s | $0.06 |
| Expense splitter | Flash-Lite only | **Stopped** at static analysis: ruff: F841 Local variable `n` is assigned to but never used 1 unsafe fix available with `--fix --unsafe-fixes`. | 4 | 0m 51s | $0.04 |
| Sales report | Flash-Lite and Flash | Worked (15 passed) | 0 | 2m 12s | $0.22 |
| Sales report | Flash-Lite and Flash | Worked (15 passed) | 2 | 3m 30s | $0.37 |
| Sales report | Flash-Lite only | **Finished, but wrong** (1 failed, 14 passed) | 3 | 0m 58s | $0.05 |
| Sales report | Flash-Lite only | **Stopped** at quality: Coverage is 66.0%, below 70% | 4 | 0m 46s | $0.03 |

## What went wrong

- **All six runs with Flash worked.** Every failure below is from the runs with Flash-Lite only.
- **Four runs stopped at a check.** In two of them the code was correct: once a generated test expected the wrong thing, and once Ruff found an unused variable that stayed. In the other two the product was wrong, and the app was right to stop.
- **One wrong product got through:** a sales report that accepted a date that does not exist. It checks only how a date looks.

## How it was measured

- Each task is a fixed request, in [tasks.py](../benchmarks/tasks.py). The agents got nothing else.
- A run **worked** if it passed all 14 stages, and its code then passed our own [checks](../benchmarks/judges/). The agents never see these checks.
- **Rejections** are the times that a check sent work back.
- A script approved the two steps where a person decides, without a look at the work.
- A run stopped if it cost more than $0.60.
- Every run counts, with one exception: if Google was overloaded, or a limit of the key was reached, the run says nothing about the agents. It is repeated, and this page says how often that happened.
- These are few runs on small tasks. They show what to expect, not an exact rate.

To repeat it, which costs money: `python -m benchmarks.run --limit-usd 4`. The raw numbers of every measurement are in [results](../benchmarks/results/).
