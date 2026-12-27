# Results

**6 of 12 runs gave a finished and correct product.** Measured on 2026-12-27 with version `v1.1.0-alpha.16`: 12 runs, for $1.69 in total.

## By models

| Models | Worked | Finished, but wrong | Typical cost | Typical time |
|---|---|---|---|---|
| Flash-Lite and Flash | 4 of 6 | 1 | $0.20 | 2m 09s |
| Flash-Lite only | 2 of 6 | 3 | $0.04 | 0m 56s |

- **Flash-Lite and Flash:** `gemini-3.1-flash-lite` plans; `gemini-3.8-flash` writes and judges code.
- **Flash-Lite only:** `gemini-3.1-flash-lite` for every agent.

Typical means the median. The cost is Google's list price for the tokens used.

## By task

| Task | Flash-Lite and Flash | Flash-Lite only |
|---|---|---|
| URL slugs | 2 of 2 | 1 of 2 |
| Expense splitter | 1 of 2 | 1 of 2 |
| Sales report | 1 of 2 | 0 of 2 |

## Every run

| Task | Models | Result | Rejections | Time | Cost |
|---|---|---|---|---|---|
| URL slugs | Flash-Lite and Flash | Worked (12 passed) | 1 | 1m 37s | $0.17 |
| URL slugs | Flash-Lite and Flash | Worked (12 passed) | 0 | 1m 01s | $0.09 |
| URL slugs | Flash-Lite only | **Stopped** at quality: pytest failed: ModuleNotFoundError: No module named 'hypothesis' | 3 | 0m 53s | $0.04 |
| URL slugs | Flash-Lite only | Worked (12 passed) | 0 | 0m 33s | $0.02 |
| Expense splitter | Flash-Lite and Flash | Worked (12 passed) | 1 | 2m 31s | $0.26 |
| Expense splitter | Flash-Lite and Flash | **Stopped** at docs: The Python examples in README.md fail: AssertionError | 5 | 3m 30s | $0.51 |
| Expense splitter | Flash-Lite only | Worked (12 passed) | 3 | 1m 03s | $0.05 |
| Expense splitter | Flash-Lite only | **Finished, but wrong** (2 failed, 10 passed) | 1 | 0m 45s | $0.03 |
| Sales report | Flash-Lite and Flash | **Finished, but wrong** (1 failed, 14 passed) | 1 | 2m 15s | $0.20 |
| Sales report | Flash-Lite and Flash | Worked (15 passed) | 1 | 2m 03s | $0.20 |
| Sales report | Flash-Lite only | **Finished, but wrong** (3 failed, 12 passed) | 2 | 1m 00s | $0.05 |
| Sales report | Flash-Lite only | **Finished, but wrong** (2 failed, 13 passed) | 3 | 1m 08s | $0.05 |

## What went wrong

- **Bad dates got through** in all three wrong sales reports. One tool checked only how a date looks, so it accepted a month 13. The other two did not check dates at all. The request asks to leave out invalid values, and the agents' own tests did not show the mistake.
- **A false claim:** one expense splitter says that it finds the fewest payments, but the function with that name only calls the simple method.
- **A missing library:** one run stopped because the tests used `hypothesis`, which the sandbox does not have. The agents are not told which libraries they can use.
- **A guide with wrong examples** stopped one run, although its code was correct.

## How it was measured

- Each task is a fixed request, in [tasks.py](../benchmarks/tasks.py). The agents got nothing else.
- A run **worked** if it passed all 14 stages, and its code then passed our own [checks](../benchmarks/judges/). The agents never see these checks.
- **Rejections** are the times that a check sent work back.
- A script approved the two steps where a person decides, without a look at the work.
- A run stopped if it cost more than $0.60.
- Every run counts, and none was repeated because it failed.
- These are few runs on small tasks. They show what to expect, not an exact rate.

To repeat it, which costs money: `python -m benchmarks.run --limit-usd 4`. The raw numbers of every measurement are in [results](../benchmarks/results/).
