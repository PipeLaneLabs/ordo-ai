"""Checks for the task "To-do list". They use only what the request says."""

import subprocess
import sys
from pathlib import Path

import pytest


def run(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "todo", *args],
        cwd=folder,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


def ok(folder: Path, *args: str) -> str:
    result = run(folder, *args)
    assert result.returncode == 0, (args, result.stderr)
    return result.stdout.strip()


def test_a_whole_day(tmp_path: Path) -> None:
    assert ok(tmp_path, "add", "Buy milk") == "1"
    assert ok(tmp_path, "add", "Call Zoë: 5 o'clock") == "2"
    assert ok(tmp_path, "add", "Sleep") == "3"
    ok(tmp_path, "done", "1")
    ok(tmp_path, "remove", "2")
    assert ok(tmp_path, "list").splitlines() == ["1 [x] Buy milk", "3 [ ] Sleep"]
    assert (tmp_path / "todo.json").exists()


def test_an_empty_list_prints_nothing(tmp_path: Path) -> None:
    assert ok(tmp_path, "list") == ""


def test_the_last_number_is_not_used_again(tmp_path: Path) -> None:
    ok(tmp_path, "add", "One")
    ok(tmp_path, "add", "Two")
    ok(tmp_path, "remove", "2")
    assert ok(tmp_path, "add", "Three") == "3"
    ok(tmp_path, "remove", "1")
    ok(tmp_path, "remove", "3")
    assert ok(tmp_path, "add", "Four") == "4"


def test_more_than_nine_tasks_stay_in_order(tmp_path: Path) -> None:
    for number in range(1, 13):
        ok(tmp_path, "add", f"Task {number}")
    lines = ok(tmp_path, "list").splitlines()
    assert lines == [f"{number} [ ] Task {number}" for number in range(1, 13)]


@pytest.mark.parametrize(
    "args", [("done", "7"), ("remove", "7"), ("add", ""), ("fly", "1")]
)
def test_an_error_changes_nothing(tmp_path: Path, args: tuple[str, ...]) -> None:
    ok(tmp_path, "add", "Buy milk")
    result = run(tmp_path, *args)
    assert result.returncode == 1
    assert result.stderr.strip()
    assert "Traceback" not in result.stderr
    assert ok(tmp_path, "list") == "1 [ ] Buy milk"
    assert ok(tmp_path, "add", "Next") == "2"


def test_each_folder_has_its_own_list(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ok(tmp_path / "a", "add", "Only here")
    assert ok(tmp_path / "b", "list") == ""
