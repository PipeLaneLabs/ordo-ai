"""Only a clear approval passes a validation gate."""

import pytest

from src.agents.tier_4.verdict import read_verdict


@pytest.mark.parametrize(
    ("report", "verdict"),
    [
        ("**Overall Status:** APPROVED", "APPROVED"),
        ("# Report\n**Overall Status:** ✅ Approved\n", "APPROVED"),
        ("**Overall Status:** REJECTED", "REJECTED"),
        ("**Overall Status:** [APPROVED / REJECTED]", "REJECTED"),
        ("**Overall Status:** pending", "REJECTED"),
        ("Everything is APPROVED", "REJECTED"),
        ("", "REJECTED"),
    ],
)
def test_verdict(report: str, verdict: str) -> None:
    assert read_verdict(report) == verdict
