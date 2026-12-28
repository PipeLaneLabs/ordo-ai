# Testing standards

## 1. Layers

Every layer runs on each pull request.

| Layer | Location | Uses |
|---|---|---|
| Unit | `tests/unit/` | One module, with real files and tools, and a stand-in for the network |
| Random input | Tests with `@given`, beside the others | Hundreds of generated inputs, to find the edge cases nobody thought of |
| API and security | `tests/api/`, `tests/security/` | HTTP requests with real tokens |
| Integration | `tests/integration/` | The compiled graph, saved runs and every real agent |
| End to end | `tests/e2e/` | A whole workflow, with only the model scripted |
| User journeys | `web/e2e/` | The real server in a real browser, at the size of a computer and a phone, with accessibility checks |
| Web components | `web/src/app.test.tsx` | The pages with a stand-in for the server |
| Speed | `tests/performance/` | The parts that every step goes through. Compared with earlier results each night |

`make test` runs all but the browser tests, and `make e2e` runs those.

## 2. Rules

- **Test through the real seam.** Calling a route function directly skips authentication, and replacing the graph with a fake hides that it does not compile. Both have happened here.
- **Fake only what is outside the process:** the model provider, GitHub, time. Use `tests/mocks/agents.py` for one agent, `tests/mocks/scripted_agents.py` for the graph and `src.demo.ScriptedLLM` for whole workflows.
- **Assert on behaviour.** A test that builds a dictionary and checks it, or only counts mock calls, proves nothing.
- **Test names state the behaviour**, such as `test_reject_wins_over_approve_in_one_message`.
- **Test both sides of a limit:** exactly at it, and one step past it.
- **Every gate has a test for the missing verdict**, not only for approve and reject.
- **A bug fix starts with a failing test.**
- Tests are deterministic and need no network, service or API key.
- Tests never write to the repository. `tests/conftest.py` runs each one in a temporary directory.
- Never replace an entry in `sys.modules` for the whole session. Patch inside a fixture.

## 3. Coverage

All Python tests together must cover at least 94% of `src`, branches included. The component tests of the web app have their own minimum in `web/vite.config.ts`; the browser tests are not counted. CI enforces both. Coverage finds untested code. It does not show that tests are good.

Code that runs in a child process, such as the part of the sandbox that locks a tool in, is tested but not counted.

## 4. Reporting

A skipped test did not pass. Report it as NOT RUN, with the reason. CI does not cover live model providers, because they cost money and answer differently each time. The [results](../results.md) measure those. It also does not cover GitHub itself, Safari or Firefox.
