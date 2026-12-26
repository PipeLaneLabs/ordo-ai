# Testing standards

## 1. Layers

| Layer | Location | Uses |
|---|---|---|
| Unit | `tests/unit/` | One module, with fakes for the network |
| Integration | `tests/integration/` | The compiled graph; one test runs every real agent offline |
| API and security | `tests/api/`, `tests/security/` | HTTP requests with real JWTs |
| End to end | `tests/e2e/` | Gated by `RUN_E2E=1` |

## 2. Rules

- **Test through the real seam.** Calling a route function directly skips authentication, and replacing the graph with a fake hides that it does not compile. Both have happened here.
- **Fake only what is outside the process:** the model provider, databases, time. Use `tests/mocks/scripted_agents.py` for graph tests and `src.demo.ScriptedLLM` for whole workflows.
- **Assert on behaviour.** A test that builds a dictionary and checks it, or only counts mock calls, proves nothing.
- **Test names state the behaviour**, such as `test_reject_wins_over_approve_in_one_message`.
- **Every gate has a test for the missing verdict**, not only for approve and reject.
- **A bug fix starts with a failing test.**
- Tests are deterministic and need no network, service or API key.
- Tests never write to the repository. `tests/conftest.py` runs each one in a temporary directory.
- Never replace an entry in `sys.modules` for the whole session. Patch inside a fixture.

## 3. Coverage

The unit suite must cover at least 70% of `src`, branches included; CI enforces it. Coverage finds untested code. It does not show that tests are good.

## 4. Reporting

A skipped test did not pass. Report it as NOT RUN, with the reason. These are not covered by CI today: live model providers, PostgreSQL, Redis and MinIO behaviour, and the container images.
