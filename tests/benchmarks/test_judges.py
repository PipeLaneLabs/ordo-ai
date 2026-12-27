"""The checks accept right products and refuse wrong ones, so the results mean something."""

from __future__ import annotations

from pathlib import Path

import pytest

from benchmarks import run
from benchmarks.run import judge
from benchmarks.tasks import TASKS

SLUGS = """
import re, unicodedata

def slugify(title: str) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = "-".join(re.findall("[a-z0-9]+", plain.lower()))
    if not slug:
        raise ValueError("nothing is left")
    return slug
"""

FAIRSPLIT = """
from itertools import combinations

def settle(expenses):
    left = {}
    for payer, cents, people in expenses:
        left[payer] = left.get(payer, 0) + cents
        for i, person in enumerate(people):
            share = cents // len(people) + (i < cents % len(people))
            left[person] = left.get(person, 0) - share
    people = [p for p in left if left[p]]
    payments = []
    while people:
        group = people
        for size in range(2, len(people) if len(people) <= 8 else 2):
            found = [g for g in combinations(people, size) if not sum(left[p] for p in g)]
            if found:
                group = list(found[0])
                break
        people = [p for p in people if p not in group]
        while any(left[p] for p in group):
            to, sender = max(group, key=left.get), min(group, key=left.get)
            cents = min(left[to], -left[sender])
            left[to] -= cents
            left[sender] += cents
            payments.append((sender, to, cents))
    return payments
"""

SALES = """
import csv, json, sys
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

def main(path):
    months, products, skipped = defaultdict(Decimal), defaultdict(Decimal), 0
    try:
        file = open(path, encoding="utf-8", newline="")
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    with file:
        for row in csv.DictReader(file):
            try:
                day, count = date.fromisoformat(row["date"]), int(row["quantity"])
                price = Decimal(row["unit_price"])
                if count < 1 or not row["product"]:
                    raise ValueError
            except (ValueError, TypeError, InvalidOperation):
                skipped += 1
                continue
            months[f"{day:%Y-%m}"] += count * price
            products[row["product"]] += count * price
    print(json.dumps({
        "total": f"{sum(months.values(), Decimal(0)):.2f}",
        "by_month": {m: f"{v:.2f}" for m, v in sorted(months.items())},
        "top_products": sorted(products, key=lambda p: (-products[p], p))[:3],
        "skipped": skipped,
    }))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
"""

FILES = {
    "slugs": ("__init__.py", SLUGS),
    "fairsplit": ("__init__.py", FAIRSPLIT),
    "salesreport": ("__main__.py", SALES),
}


async def verdict(name: str, code: str, tmp_path: Path) -> tuple[bool, str]:
    package = tmp_path / "built" / "src" / name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / FILES[name][0]).write_text(code)
    task = next(task for task in TASKS if task.name == name)
    return await judge(task, tmp_path / "built", tmp_path / "judged")


@pytest.mark.parametrize("name", FILES)
async def test_a_right_product_passes(name: str, tmp_path: Path) -> None:
    correct, checks = await verdict(name, FILES[name][1], tmp_path)
    assert correct, (checks, (tmp_path / "judged" / "output.txt").read_text())


@pytest.mark.parametrize(
    ("name", "right", "wrong"),
    [
        ("slugs", '"NFKD", title', '"NFC", title'),  # "Café" becomes "caf"
        ("slugs", 'raise ValueError("nothing is left")', 'return ""'),
        # The last people pay the odd cents, not the first
        ("fairsplit", "i < cents %", "len(people) - 1 - i < cents %"),
        ("fairsplit", "if len(people) <= 8 else 2", "* 0"),  # Too many payments
        ("salesreport", "Decimal(row", "Decimal(1) * int(row"),
        ("salesreport", "(-products[p], p)", "-products[p]"),
        ("salesreport", "return 1", "return 0"),
    ],
)
async def test_a_wrong_product_fails(
    name: str, right: str, wrong: str, tmp_path: Path
) -> None:
    code = FILES[name][1]
    assert code.count(right) == 1
    correct, checks = await verdict(name, code.replace(right, wrong), tmp_path)
    assert not correct
    assert "failed" in checks


async def test_nothing_built_is_wrong(tmp_path: Path) -> None:
    (tmp_path / "built").mkdir()
    assert not (await judge(TASKS[0], tmp_path / "built", tmp_path / "judged"))[0]


async def test_a_product_that_hangs_is_wrong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "_JUDGE_SECONDS", 3)
    correct, checks = await verdict("slugs", "while True:\n    pass\n", tmp_path)
    assert (correct, checks) == (False, "the checks did not finish")
