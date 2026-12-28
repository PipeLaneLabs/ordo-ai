"""Checks for the task "Calculator". They use only what the request says."""

import random
import re
from fractions import Fraction

import pytest
from calc import calculate


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("1 + 2 * 3", Fraction(7)),
        ("(1 + 2) * 3", Fraction(9)),
        ("2^3^2", Fraction(512)),
        ("-2^2", Fraction(-4)),
        ("(-2)^2", Fraction(4)),
        ("2^-1", Fraction(1, 2)),
        ("2 * -3", Fraction(-6)),
        ("-(1 + 2)", Fraction(-3)),
        ("8 - 3 - 2", Fraction(3)),
        ("8 / 4 / 2", Fraction(1)),
        ("0.1 + 0.2", Fraction(3, 10)),
        ("1/3", Fraction(1, 3)),
        ("  7  ", Fraction(7)),
    ],
)
def test_examples(expression: str, value: Fraction) -> None:
    result = calculate(expression)
    assert result == value
    assert isinstance(result, Fraction)


@pytest.mark.parametrize(
    "expression",
    ["", "  ", "2 +", "* 2", "(1", "1)", "()", "1 2", "1.2.3", "2 ** 3", "a", "2 $ 3"],
)
def test_not_an_expression(expression: str) -> None:
    with pytest.raises(ValueError):
        calculate(expression)


def test_an_exponent_must_be_whole() -> None:
    with pytest.raises(ValueError):
        calculate("4^0.5")


@pytest.mark.parametrize("expression", ["1/0", "3 / (2 - 2)"])
def test_division_by_zero(expression: str) -> None:
    with pytest.raises(ZeroDivisionError):
        calculate(expression)


def make(rng: random.Random, depth: int) -> str:
    """Write a random expression. Python reads it the same way, with ** for ^."""
    kind = rng.random()
    if depth == 0 or kind < 0.2:
        return rng.choice(
            [str(rng.randint(0, 20)), f"{rng.randint(0, 9)}.{rng.randint(0, 99):02}"]
        )
    if kind < 0.35:
        return f"-({make(rng, depth - 1)})"
    if kind < 0.5:
        return f"({make(rng, depth - 1)})^{rng.randint(0, 3)}"
    space = rng.choice(["", " "])
    left, right = make(rng, depth - 1), make(rng, depth - 1)
    if kind < 0.65:
        left = f"({left})"
    if kind > 0.8:
        right = f"({right})"
    return f"{left}{space}{rng.choice('+-*/')}{space}{right}"


def test_random_expressions() -> None:
    rng = random.Random(5)
    for _ in range(1500):
        expression = make(rng, 4)
        # An exponent stays a plain number, because Fraction ** Fraction can be a float.
        python = re.sub(r"(?<![\^\d.])(\d+(?:\.\d+)?)", r"Fraction('\1')", expression)
        try:
            expected = eval(python.replace("^", "**"), {"Fraction": Fraction})
        except ZeroDivisionError:
            with pytest.raises(ZeroDivisionError):
                calculate(expression)
            continue
        assert calculate(expression) == expected, expression
