# ADR-0003: One workspace directory per workflow

**Status:** accepted, 2026-12-25

## Context

Agents wrote to the current directory and ran shell commands there. Two workflows overwrote each other's files, generated files could replace this repository's own, and the tools inherited every API key.

## Decision

Each workflow gets `<WORKSPACE_DIR>/<workflow_id>`. `Workspace` refuses paths that leave it, and runs tools there without a shell, with a timeout and with an environment that contains no secrets.

## Consequences

- Workflows can run at the same time.
- This contains mistakes, not attacks. Generated tests still run as the same operating system user (roadmap item D-01).
