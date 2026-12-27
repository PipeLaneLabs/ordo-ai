"""The file that keeps the runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.exceptions import ConfigurationError
from src.storage import run_store
from src.storage.run_store import RunStore


def test_a_run_comes_back_with_its_newest_document_and_all_its_texts(
    tmp_path: Path,
) -> None:
    path = tmp_path / "new" / "runs.db"
    store = RunStore(path)
    store.save("a", "first", files=[("x.py", 0, "1")], texts=[(0, "ask", "answer")])
    store.save("b", "other")
    store.save("a", "second", files=[("x.py", 3, "2")])
    store.close()

    store = RunStore(path)
    assert store.documents() == ["second", "other"]
    assert store.files("a") == [("x.py", 0, "1"), ("x.py", 3, "2")]
    assert store.texts("a") == [(0, "ask", "answer")]
    assert store.files("b") == []
    assert path.stat().st_mode & 0o077 == 0  # Only the owner may read it


def test_a_save_that_fails_changes_nothing(tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs.db")
    store.save("a", "good")
    with pytest.raises(sqlite3.Error):
        store.save("a", "bad", files=[("x.py", 0, None)])  # type: ignore[list-item]
    assert store.documents() == ["good"]


def test_a_second_server_cannot_use_the_same_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_store, "_WAIT_SECONDS", 0)
    path = tmp_path / "runs.db"
    for _ in range(2):  # New, and then as it was left by an earlier server
        first = RunStore(path)
        with pytest.raises(ConfigurationError, match="another server"):
            RunStore(path)
        first.close()


def test_runs_of_a_newer_version_are_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "runs.db"
    RunStore(path).close()
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(ConfigurationError, match="newer version"):
        RunStore(path)


def test_a_file_that_is_no_database_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "runs.db"
    path.write_text("this is not a database, " * 100)
    with pytest.raises(ConfigurationError, match="not a database"):
        RunStore(path)


def test_a_directory_that_cannot_be_made_is_explained(tmp_path: Path) -> None:
    (tmp_path / "file").touch()
    with pytest.raises(ConfigurationError, match="cannot write the saved runs"):
        RunStore(tmp_path / "file" / "runs.db")
