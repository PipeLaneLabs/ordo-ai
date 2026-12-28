"""Saved runs in one SQLite file, so that they survive a restart.

The store knows nothing of what a run means: it keeps one JSON document for each run,
and beside it the long texts, which are written once and read only when needed.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from pathlib import Path

from src.exceptions import ConfigurationError

_VERSION = 1
_SCHEMA = """
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    document TEXT NOT NULL
);
CREATE TABLE file_versions (
    run_id TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    event INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (run_id, path, event)
);
CREATE TABLE step_texts (
    run_id TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    given TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (run_id, number)
);
"""
# A server that is just stopping may still hold the file.
_WAIT_SECONDS = 5


class RunStore:
    """One open database. Only one process can have it open."""

    def __init__(self, path: Path) -> None:
        """Open the file, and create it if it does not exist.

        Raises:
            ConfigurationError: If it cannot be written, another server uses it, a newer
                version of the app wrote it, or it is not a database.
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Prompts and code are nobody else's business.
            path.touch(mode=0o600)
        except OSError as e:
            raise ConfigurationError(
                "RUNS_DATABASE", f"cannot write the saved runs: {e}"
            ) from e
        self._db = sqlite3.connect(path, timeout=_WAIT_SECONDS, isolation_level=None)
        try:
            self._prepare()
        except sqlite3.Error as e:
            self._db.close()
            raise ConfigurationError(
                "RUNS_DATABASE",
                f"cannot open the saved runs: {e}. Is another server using them?",
            ) from e
        except ConfigurationError:
            self._db.close()
            raise

    def _prepare(self) -> None:
        # Two servers would each continue the other's runs.
        self._db.execute("PRAGMA locking_mode = EXCLUSIVE")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("BEGIN EXCLUSIVE")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > _VERSION:
            raise ConfigurationError(
                "RUNS_DATABASE", "a newer version of the app saved these runs"
            )
        if version == 0:
            for statement in _SCHEMA.split(";"):
                self._db.execute(statement)
            self._db.execute(f"PRAGMA user_version = {_VERSION}")
        self._db.execute("COMMIT")

    def close(self) -> None:
        """Close the file, so that another server can use it."""
        self._db.close()

    def problem(self) -> str | None:
        """Say why nothing can be saved, or None if it can."""
        try:
            # Taking the lock to write shows more than reading, and changes nothing.
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute("ROLLBACK")
        except sqlite3.Error as e:
            return str(e)
        return None

    def save(
        self,
        run_id: str,
        document: str,
        files: Iterable[tuple[str, int, str]] = (),
        texts: Iterable[tuple[int, str, str]] = (),
    ) -> None:
        """Save the present state of a run, all of it or nothing.

        Args:
            run_id: Names the run.
            document: Replaces the document that was saved before.
            files: New file versions: path, event number and text.
            texts: New step texts: number, what was given and what came back.
        """
        self._db.execute("BEGIN")
        try:
            self._db.execute(
                "INSERT INTO runs VALUES (?, ?)"
                " ON CONFLICT (id) DO UPDATE SET document = excluded.document",
                (run_id, document),
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO file_versions VALUES (?, ?, ?, ?)",
                ((run_id, *file) for file in files),
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO step_texts VALUES (?, ?, ?, ?)",
                ((run_id, *text) for text in texts),
            )
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def documents(self) -> list[str]:
        """Return the document of every run, the oldest first."""
        rows = self._db.execute("SELECT document FROM runs ORDER BY rowid")
        return [document for (document,) in rows]

    def files(self, run_id: str) -> list[tuple[str, int, str]]:
        """Return every file version of a run, the oldest first."""
        return self._db.execute(
            "SELECT path, event, text FROM file_versions WHERE run_id = ?"
            " ORDER BY event, path",
            (run_id,),
        ).fetchall()

    def texts(self, run_id: str) -> list[tuple[int, str, str]]:
        """Return the texts of every step of a run, in order."""
        return self._db.execute(
            "SELECT number, given, result FROM step_texts WHERE run_id = ?"
            " ORDER BY number",
            (run_id,),
        ).fetchall()
