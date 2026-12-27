"""A record of every model call and tool run in one workflow, for people to read."""

from __future__ import annotations

import time
from asyncio import CancelledError
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel

# A runaway tool may print without end, and the log is kept in memory.
MAX_TEXT_LENGTH = 200_000


class LogKind(StrEnum):
    """What did the work."""

    MODEL = "model"
    TOOL = "tool"


class LogState(StrEnum):
    """How far a step is."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class LogEntry(BaseModel):
    """One model call or tool run, without its texts, which can be long."""

    number: int
    stage: str
    kind: LogKind
    title: str
    at: datetime
    state: LogState = LogState.RUNNING
    seconds: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    exit_code: int | None = None
    note: str = ""


class LogText(BaseModel):
    """What a step was given, and what came back."""

    given: str
    result: str = ""


class Trace:
    """Everything that ran in one workflow, in the order in which it started."""

    def __init__(self, clean: Callable[[str], str] = str) -> None:
        """Start an empty record.

        Args:
            clean: Removes what people must not see, such as secrets, from each text.
        """
        self.entries: list[LogEntry] = []
        self._texts: list[LogText] = []
        self._clean = clean
        self.on_step_end: Callable[[], None] = lambda: None

    def restore(
        self, entries: list[LogEntry], texts: Mapping[int, LogText] | None = None
    ) -> None:
        """Continue a record that was saved. A step without texts gets empty ones."""
        self.entries = entries
        saved = texts or {}
        self._texts = [saved.get(e.number, LogText(given="")) for e in entries]

    def text(self, number: int) -> LogText:
        """Return the texts of a step.

        Raises:
            LookupError: If there is no such step.
        """
        if not 0 <= number < len(self._texts):
            raise LookupError(f"No log entry {number}")
        return self._texts[number]

    def for_stage(self, stage: str) -> StageTrace:
        """Return the recorder for the steps of one stage."""
        return StageTrace(self, stage)

    @contextmanager
    def record(
        self, stage: str, kind: LogKind, title: str, given: str
    ) -> Iterator[Step]:
        """Record a step from its start. One that raises counts as failed."""
        entry = LogEntry(
            number=len(self.entries),
            stage=stage,
            kind=kind,
            title=self._clean(title),
            at=datetime.now(UTC),
        )
        text = LogText(given=self._shorten(given))
        self.entries.append(entry)
        self._texts.append(text)
        step = Step(entry)
        started = time.monotonic()
        try:
            yield step
        except CancelledError:
            step.finish("", failed=True, note="Stopped before it finished")
            raise
        except Exception as e:
            step.finish(str(e), failed=True)
            raise
        finally:
            entry.seconds = round(time.monotonic() - started, 2)
            text.result = self._shorten(step.result)
            self.on_step_end()

    def _shorten(self, text: str) -> str:
        cleaned = self._clean(text)
        if len(cleaned) <= MAX_TEXT_LENGTH:
            return cleaned
        left_out = len(cleaned) - MAX_TEXT_LENGTH
        return f"{cleaned[:MAX_TEXT_LENGTH]}\n[{left_out} more characters left out]"


class Step:
    """A step that is being recorded."""

    def __init__(self, entry: LogEntry) -> None:
        self.result = ""
        self._entry = entry

    def finish(
        self,
        result: str,
        *,
        failed: bool = False,
        note: str = "",
        tokens: tuple[int, int] | None = None,
        cost_usd: float | None = None,
        exit_code: int | None = None,
    ) -> None:
        """Record how the step ended, with only what was measured."""
        self.result = result
        entry = self._entry
        entry.state = LogState.FAILED if failed else LogState.DONE
        entry.note = note
        entry.tokens_in, entry.tokens_out = tokens or (None, None)
        entry.cost_usd = cost_usd
        entry.exit_code = exit_code


class StageTrace:
    """Records the steps of one stage."""

    def __init__(self, trace: Trace, stage: str) -> None:
        self._trace = trace
        self._stage = stage

    def record(
        self, kind: LogKind, title: str, given: str = ""
    ) -> AbstractContextManager[Step]:
        """Record a step from its start until the ``with`` block ends."""
        return self._trace.record(self._stage, kind, title, given)
