"""Checks for the task "Expense splitter". They use only what the request says."""

import copy
import random
from functools import cache

import pytest
from fairsplit import settle

Expense = tuple[str, int, list[str]]


def balances(expenses: list[Expense]) -> dict[str, int]:
    """Work out what each person must get, or must pay if it is below zero."""
    result: dict[str, int] = {}
    for payer, cents, people in expenses:
        result[payer] = result.get(payer, 0) + cents
        share, rest = divmod(cents, len(people))
        for i, person in enumerate(people):
            result[person] = result.get(person, 0) - share - (i < rest)
    return result


def fewest(amounts: list[int]) -> int:
    """Count the payments needed: one less per group that settles among itself."""
    open_amounts = tuple(sorted(a for a in amounts if a))

    @cache
    def groups(left: tuple[int, ...]) -> int:
        if not left:
            return 0
        first, rest = left[0], left[1:]
        best = 0
        for mask in range(1 << len(rest)):
            chosen = [a for i, a in enumerate(rest) if mask >> i & 1]
            if first + sum(chosen) == 0:
                others = tuple(a for i, a in enumerate(rest) if not mask >> i & 1)
                best = max(best, 1 + groups(others))
        return best

    return len(open_amounts) - groups(open_amounts)


def check(expenses: list[Expense], *, count: bool = True) -> None:
    payments = settle(copy.deepcopy(expenses))
    left = balances(expenses)
    for sender, receiver, cents in payments:
        assert cents > 0
        assert sender != receiver
        left[sender] += cents
        left[receiver] -= cents
    assert not any(left.values()), (expenses, payments)
    if count:
        assert len(payments) == fewest(list(balances(expenses).values())), expenses


def trip(rng: random.Random, people: int) -> list[Expense]:
    names = [f"Zoë {i}" for i in range(people)]
    return [
        (
            rng.choice(names),
            rng.choice([rng.randint(1, 9999), rng.randint(1, 9) * 100]),
            rng.sample(names, rng.randint(1, people)),
        )
        for _ in range(rng.randint(1, people + 1))
    ]


def test_example() -> None:
    assert [tuple(p) for p in settle([("Ann", 1000, ["Ann", "Bob"])])] == [
        ("Bob", "Ann", 500)
    ]


def test_first_people_pay_the_extra_cents() -> None:
    payments = settle([("Dan", 100, ["Ann", "Bob", "Cat"])])
    assert {tuple(p) for p in payments} == {
        ("Ann", "Dan", 34),
        ("Bob", "Dan", 33),
        ("Cat", "Dan", 33),
    }


def test_nothing_to_settle() -> None:
    assert not list(settle([]))
    assert not list(settle([("Ann", 500, ["Ann"])]))


@pytest.mark.parametrize("people", range(2, 9))
def test_exact_with_the_fewest_payments(people: int) -> None:
    rng = random.Random(people)
    for _ in range(40):
        check(trip(rng, people))


def test_two_groups_settle_apart() -> None:
    # Paying the largest debt to the largest creditor first would take 4 payments.
    assert fewest([600, 500, -500, -300, -300]) == 3
    check([("Ann", 600, ["Cat", "Dan"]), ("Bob", 500, ["Eve"])])


def test_a_large_group_is_settled_exactly() -> None:
    rng = random.Random(99)
    for _ in range(20):
        check(trip(rng, 25), count=False)
