"""The fixed tasks and the models that try them.

A request says exactly what the result must look like from outside, because the checks
in ``judges/`` use it without a person's help. The agents never see those checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

JUDGES = Path(__file__).parent / "judges"


@dataclass(frozen=True)
class Task:
    """Something to build; ``judges/check_<name>.py`` decides whether it is right."""

    name: str
    title: str
    request: str

    @property
    def judge(self) -> Path:
        """Return the file with this task's checks."""
        return JUDGES / f"check_{self.name}.py"


@dataclass(frozen=True)
class Setup:
    """The model for most agents, and the one for those that write or judge code."""

    name: str
    model: str
    code_model: str


TASKS = (
    Task(
        "slugs",
        "URL slugs",
        "Create a Python package `slugs` with a function `slugify(title: str) -> str` "
        "that turns a title into a URL slug: lower case, words joined by one hyphen, "
        "and only the letters a to z, digits and hyphens. Accented letters lose their "
        'accent, so "Café au lait!" becomes "cafe-au-lait". Raise ValueError if '
        'nothing is left, as for "!!!".',
    ),
    Task(
        "fairsplit",
        "Expense splitter",
        "Create a Python package `fairsplit` with a function `settle(expenses: "
        "list[tuple[str, int, list[str]]]) -> list[tuple[str, str, int]]`. An expense "
        "is who paid, how many cents, and who shares it equally. If the cents do not "
        "divide evenly, the first people on that list each pay one cent more. Return "
        "the payments that settle all debts, as (from, to, cents). For up to 8 people "
        "it must be the fewest payments possible.",
    ),
    Task(
        "salesreport",
        "Sales report",
        "Create a Python command-line tool, run as `python -m salesreport sales.csv`, "
        "that sums up a CSV file with the header date,product,quantity,unit_price and "
        "rows such as 2026-03-14,Tea,3,4.50. Print one JSON object with these keys: "
        '"total", the revenue; "by_month", an object with the revenue of each month, '
        'such as "2026-03", in the order of the months; "top_products", a list with '
        "the names of the 3 products with the most revenue, the highest first, and in "
        'alphabetical order if equal; "skipped", the number of rows left out because '
        "a value is missing or invalid, or the quantity is below 1. Money is text with "
        'two decimals, such as "13.50". If the file does not exist, print an error to '
        "stderr and exit with code 1.",
    ),
)

# The agents were never improved on these, so they show what to expect of a new request.
# That ends as soon as a result here leads to a change in an agent.
NEW_TASKS = (
    Task(
        "calc",
        "Calculator",
        "Create a Python package `calc` with a function `calculate(expression: str) -> "
        "Fraction`, with Fraction from the standard library, that works out an "
        "arithmetic expression exactly. It has numbers such as 12 and 0.5, the "
        "operators + - * / and ^ for powers, brackets, a minus sign before a number or "
        "a bracket, and spaces between any of them. ^ binds strongest and works from "
        "right to left, so 2^3^2 is 512 and -2^2 is -4. An exponent must be a whole "
        "number, and can be negative. Raise ValueError for anything that is not a valid "
        "expression, and ZeroDivisionError for a division by zero. Do not use eval.",
    ),
    Task(
        "freeslots",
        "Free time",
        "Create a Python package `freeslots` with a function `free_slots(busy: "
        "list[tuple[str, str]], start: str, end: str, minutes: int) -> list[tuple[str, "
        'str]]` that finds the free time in one day. Times are text such as "09:30", '
        'from "00:00" to "24:00". The meetings in busy are in any order, can overlap, '
        "and can lie partly or wholly outside start to end. Return every gap between "
        "start and end that is at least that many minutes long, each as long as "
        "possible, in order. Raise ValueError for a time that does not exist, for a "
        "meeting or a day that ends before it starts, and for minutes below 1.",
    ),
    Task(
        "todo",
        "To-do list",
        "Create a Python command-line tool, run as `python -m todo`, that keeps a to-do "
        "list in the file todo.json in the current folder. `add TEXT` adds a task and "
        "prints only its number. Numbers start at 1 and are never used again, not even "
        "after a removal. `done NUMBER` marks a task as done, and `remove NUMBER` "
        "deletes it. `list` prints one line for each task in the order of the numbers, "
        "such as `1 [ ] Buy milk`, or `1 [x] Buy milk` if it is done, and nothing if "
        "there are no tasks. A number that does not exist, an empty text or an unknown "
        "command prints an error to stderr, exits with code 1 and changes nothing.",
    ),
)

SETUPS = (
    Setup("Flash-Lite and Flash", "gemini-3.1-flash-lite", "gemini-3.8-flash"),
    Setup("Flash-Lite only", "gemini-3.1-flash-lite", "gemini-3.1-flash-lite"),
)
