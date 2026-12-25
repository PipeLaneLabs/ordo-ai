"""Reading the verdict out of a validation report written by a model."""

from __future__ import annotations

import re
from typing import Literal


_STATUS_LINE = re.compile(r"\*\*Overall Status:\*\*(.*)", re.IGNORECASE)


def read_verdict(report: str) -> Literal["APPROVED", "REJECTED"]:
    """Return the report's verdict, treating anything unclear as a rejection.

    Only an "Overall Status" line that says approved, and does not also say
    rejected, counts. A missing line or an unfilled template never passes the gate.
    """
    match = _STATUS_LINE.search(report)
    if match is None:
        return "REJECTED"
    status = match[1].upper()
    return (
        "APPROVED" if "APPROVED" in status and "REJECTED" not in status else "REJECTED"
    )
