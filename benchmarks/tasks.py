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

SETUPS = (
    Setup("Flash-Lite and Flash", "gemini-3.1-flash-lite", "gemini-3.8-flash"),
    Setup("Flash-Lite only", "gemini-3.1-flash-lite", "gemini-3.1-flash-lite"),
)
