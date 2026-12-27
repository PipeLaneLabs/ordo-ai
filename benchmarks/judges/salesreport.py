"""Checks for the task "Sales report". They use only what the request says."""

import csv
import json
import random
import subprocess
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

HEADER = ["date", "product", "quantity", "unit_price"]


def run(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "salesreport", str(path)],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


def report(folder: Path, rows: list[list[str]]) -> dict[str, Any]:
    path = folder / "sales.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows([HEADER, *rows])
    result = run(path)
    assert result.returncode == 0, result.stderr
    found: dict[str, Any] = json.loads(result.stdout)
    return found


def test_example(tmp_path: Path) -> None:
    rows = [
        ["2026-04-01", "Coffee", "1", "10.00"],
        ["2026-03-14", "Tea", "3", "4.50"],
        ["2026-03-20", "Milk", "2", "0.05"],
    ]
    found = report(tmp_path, rows)
    assert found == {
        "total": "23.60",
        "by_month": {"2026-03": "13.60", "2026-04": "10.00"},
        "top_products": ["Tea", "Coffee", "Milk"],
        "skipped": 0,
    }
    assert list(found["by_month"]) == ["2026-03", "2026-04"]


def test_no_sales(tmp_path: Path) -> None:
    assert report(tmp_path, []) == {
        "total": "0.00",
        "by_month": {},
        "top_products": [],
        "skipped": 0,
    }


@pytest.mark.parametrize(
    "row",
    [
        ["2026-13-01", "Tea", "1", "1.00"],
        ["yesterday", "Tea", "1", "1.00"],
        ["", "Tea", "1", "1.00"],
        ["2026-01-01", "", "1", "1.00"],
        ["2026-01-01", "Tea", "many", "1.00"],
        ["2026-01-01", "Tea", "0", "1.00"],
        ["2026-01-01", "Tea", "-2", "1.00"],
        ["2026-01-01", "Tea", "1", "cheap"],
        ["2026-01-01", "Tea", "1", ""],
        ["2026-01-01", "Tea"],
    ],
)
def test_a_bad_row_is_counted_and_left_out(tmp_path: Path, row: list[str]) -> None:
    found = report(tmp_path, [["2026-01-02", "Tea", "2", "1.50"], row])
    assert found["skipped"] == 1
    assert found["total"] == "3.00"
    assert found["by_month"] == {"2026-01": "3.00"}


def test_equal_products_are_in_alphabetical_order(tmp_path: Path) -> None:
    rows = [["2026-01-01", name, "1", "2.00"] for name in ("Pear", "Fig", "Apple")]
    rows += [["2026-01-01", "Tea, green", "1", "9.00"]]
    assert report(tmp_path, rows)["top_products"] == ["Tea, green", "Apple", "Fig"]


def test_many_sales_add_up_to_the_cent(tmp_path: Path) -> None:
    rng = random.Random(3)
    months: dict[str, Decimal] = defaultdict(Decimal)
    products: dict[str, Decimal] = defaultdict(Decimal)
    rows = []
    for _ in range(3000):
        day = (
            f"{rng.randint(2024, 2026)}-{rng.randint(1, 12):02}-{rng.randint(1, 28):02}"
        )
        name = rng.choice(["Tee", "Käse", "Brot", "Öl", "Salz"])
        quantity, price = rng.randint(1, 9), Decimal(rng.randint(1, 9999)) / 100
        rows.append([day, name, str(quantity), f"{price:.2f}"])
        months[day[:7]] += quantity * price
        products[name] += quantity * price
    found = report(tmp_path, rows)
    assert found["total"] == f"{sum(months.values()):.2f}"
    assert found["by_month"] == {m: f"{v:.2f}" for m, v in sorted(months.items())}
    top = sorted(products, key=lambda name: (-products[name], name))[:3]
    assert found["top_products"] == top


def test_a_missing_file_is_an_error(tmp_path: Path) -> None:
    result = run(tmp_path / "missing.csv")
    assert result.returncode == 1
    assert result.stderr.strip()
    assert "Traceback" not in result.stderr
