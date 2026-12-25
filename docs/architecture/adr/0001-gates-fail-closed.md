# ADR-0001: Quality gates fail closed, and tools outrank the model

**Status:** accepted, 2026-12-25

## Context

Static analysis approved by default when the model's reply had no verdict. The security and product gates passed unless one exact rejection phrase appeared. A malformed or cut-off reply therefore passed every check.

## Decision

- Each gate is a function in `src/orchestration/nodes.py` that passes only on an explicit approval.
- A failed Black, Ruff or mypy run rejects the code whatever the model says. So does a tool that is missing or times out.
- Tests pass only with a zero pytest exit code and at least 70% coverage.
- A rejected stage goes to the deviation handler. The third rejection in a workflow escalates to a person, and the workflow ends as failed.

## Consequences

- An image without the development tools rejects all generated code, so the images install them.
- Models that format their verdict badly cause extra rejections. That costs tokens but never lets bad work through.
