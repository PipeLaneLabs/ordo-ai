# ADR-0004: A web app of our own, served by the API

**Status:** accepted, 2026-12-27

## Context

The Chainlit page is a chat. It cannot show a run as a whole, compare two versions of a file, or take a comment on one line. People also could not see what the agents asked a model, or what a tool printed.

## Decision

- `web/` is a React and TypeScript app without a component library. The API serves its build at `/app/` with a strict content security policy, so there is one address, one login and no CORS.
- It asks the API for news about once a second. A run lasts minutes and few people watch it, so a second kind of connection is not worth its cost.
- `Trace` records every model call and tool run at the two places that all of them pass: `BaseAgent._call_llm` and `Workspace.run`. An agent cannot do either without a log entry.
- The full prompts, answers and tool output are shown to everyone who may view a run. Secrets in the settings and local paths are removed first.
- The demo page is the same app with a recorded run in place of the API.

## Consequences

- Logs are saved with the run ([ADR-0006](0006-saved-runs-in-sqlite.md)). One text keeps at most 200,000 characters.
- A model call that is repeated after a network error is one entry, which only takes longer.
- `web/` needs Node.js to build and has its own lint, types and tests in CI.
