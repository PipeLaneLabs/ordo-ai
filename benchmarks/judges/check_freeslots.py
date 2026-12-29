"""Checks for the task "Free time". They use only what the request says."""

import random

import pytest
from freeslots import free_slots


def text(minute: int) -> str:
    return f"{minute // 60:02}:{minute % 60:02}"


def found(
    busy: list[tuple[str, str]], start: str, end: str, minutes: int
) -> list[tuple[str, ...]]:
    return [tuple(slot) for slot in free_slots(list(busy), start, end, minutes)]


def test_example() -> None:
    busy = [("13:00", "14:30"), ("09:30", "10:00")]
    assert found(busy, "09:00", "17:00", 60) == [("10:00", "13:00"), ("14:30", "17:00")]


def test_a_whole_free_day() -> None:
    assert found([], "00:00", "24:00", 1) == [("00:00", "24:00")]


def test_a_gap_of_exactly_the_length_counts() -> None:
    busy = [("10:00", "11:00"), ("11:30", "12:00")]
    assert found(busy, "10:00", "12:00", 30) == [("11:00", "11:30")]
    assert found(busy, "10:00", "12:00", 31) == []


def test_a_long_meeting_hides_a_short_one() -> None:
    busy = [("09:00", "12:00"), ("09:30", "10:00")]
    assert found(busy, "09:00", "13:00", 1) == [("12:00", "13:00")]


def test_meetings_outside_the_day() -> None:
    busy = [("07:00", "09:15"), ("16:45", "23:00"), ("05:00", "06:00")]
    assert found(busy, "09:00", "17:00", 1) == [("09:15", "16:45")]


@pytest.mark.parametrize(
    ("busy", "start", "end", "minutes"),
    [
        ([("25:00", "26:00")], "09:00", "17:00", 1),
        ([("10:60", "11:00")], "09:00", "17:00", 1),
        ([("10:00", "24:01")], "09:00", "17:00", 1),
        ([("noon", "13:00")], "09:00", "17:00", 1),
        ([("", "13:00")], "09:00", "17:00", 1),
        ([("12:00", "11:00")], "09:00", "17:00", 1),
        ([], "17:00", "09:00", 1),
        ([], "09:00", "17:99", 1),
        ([], "09:00", "17:00", 0),
        ([], "09:00", "17:00", -5),
    ],
)
def test_wrong_input(
    busy: list[tuple[str, str]], start: str, end: str, minutes: int
) -> None:
    with pytest.raises(ValueError):
        free_slots(busy, start, end, minutes)


def slow_answer(
    busy: list[list[int]], start: int, end: int, minutes: int
) -> list[tuple[str, str]]:
    """Find the free slots by looking at every minute of the day."""
    taken = {minute for a, b in busy for minute in range(a, b)}
    slots, begin = [], None
    for minute in range(start, end + 1):
        free = minute < end and minute not in taken
        if free and begin is None:
            begin = minute
        if not free and begin is not None:
            if minute - begin >= minutes:
                slots.append((text(begin), text(minute)))
            begin = None
    return slots


def test_random_days() -> None:
    rng = random.Random(8)
    for _ in range(500):
        start, end = sorted(rng.sample(range(1441), 2))
        busy = [sorted(rng.sample(range(1441), 2)) for _ in range(rng.randint(0, 6))]
        minutes = rng.randint(1, 90)
        meetings = [(text(a), text(b)) for a, b in busy]
        assert found(meetings, text(start), text(end), minutes) == slow_answer(
            busy, start, end, minutes
        ), meetings
