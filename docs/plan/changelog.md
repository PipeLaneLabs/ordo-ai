# Changelog

## Unreleased

### Added

- **A web app** at `http://localhost:8000`: describe what you want, watch the 14 stages live, read every file and what changed between attempts, comment on a line, and approve or send the work back. It works on a phone, and a demo run in it is free.
- **A model for each role**, from Google Gemini, OpenAI or OpenRouter. The app offers the providers whose key is set, and one key is enough. A tier can be set at once.
- **A log window** for every run: each model call with its full prompt and answer, each tool run with its output and exit code, and each decision, with time, tokens and cost. It follows a run live, and can be searched.
- **[Published results](../results.md)**: three fixed tasks, each built twice with two choices of models, and judged by checks that the agents never see. Two versions are measured so far. Three more tasks, which the agents were never improved on, were built twice each with the default models.
- **A sandbox** for generated code: it can use only its own project folder, has no network, and cannot reach the app or its keys. Without a working sandbox, the app does not start. This needs Linux 6.2 or later: use Docker or a codespace on Windows and macOS.
- `POST /auth/login`, and routes for the list of runs, their steps, files, download, sending back and stopping.

### Changed

- The settings `CHAINLIT_USERNAME` and `CHAINLIT_PASSWORD` are now `APP_USERNAME` and `APP_PASSWORD`. **Change them in your `.env` file or Codespaces secrets.**
- `/ready` tries the parts that a workflow needs: saved runs and the sandbox. Before, it asked databases that no workflow used.

### Removed

- The chat page, with its playground mode. The web app replaces it.
- PostgreSQL, Redis and MinIO, with their settings, scripts and containers. No workflow used them.
- Code that nothing used: the commit agent with `ENABLE_COMMIT_AGENT`, the PostgreSQL checkpoints with their migrations, five functions of the deviation handler, and the first demo page. One of those functions reported that it had restored earlier work when it had not.

### Fixed

- Pages for the browser (HTML, CSS, SVG) are accepted, and tests can load them inside the sandbox. Before, one such file sent the whole code back. The security and product reviewers read these files and JavaScript too.
- A busy or limited model gets four tries over about a minute and a half. Before, it got three tries in three seconds, and one short outage ended the run.
- A run that ends because of the provider says why, such as a busy model or a used-up limit, and its logs quote the provider. Before, it only pointed to the server's log.
- A review that says "approved" but lists something that must be fixed is a rejection, however its heading is written. Before, one form of the heading let it through.
- An emoji in a project's description or command no longer breaks its configuration file.
- A malformed reply from OpenRouter is tried again. Before, it ended the run.
- A static analysis verdict or a file that cannot be read is a rejection. Before, some of them crashed the stage.
- Hints on a finished run and line numbers have enough contrast, and line numbers are large enough to tap.
- The product check lists every rule of the request with a test for each, and tests try impossible values. Before, three of four sales reports accepted dates that do not exist.
- An agent whose guide has a wrong example sees the real value. Before, it could only guess again.
- Agents know which libraries they can import. Before, a run could end over a library that the sandbox does not have.
- The summary of a finished run is readable on a phone. Before, its facts were squeezed into a narrow column.
- A program that a generated test leaves running is stopped when its tool ends.
- Stopping a run also stops the tool that it is running. Before, the tool ran on.
- A dependency document that says "GPL: none found" passes the licence check. Before, it was rejected three times, and the run ended.

- Agents know that the product is Python, and settle open details themselves. Before, the first run with a real model stopped at the requirements check, because nobody had chosen a language.
- An agent that must redo its work gets the reasons and its previous version. Before, only the engineer did, and the others started again without knowing what was wrong.
- Rejected work can only go back. Before, the rejection handler could send it to a later stage, and the run finished without passing the gate that rejected it.
- A reply that the model did not finish is asked for once more, with more room, and then rejected. Before, half a report counted as a whole one.
- The app formats generated code itself. Before, the engineer was told a line limit that Black does not accept, and a run could end over one long line.
- Generated test files with the same name in different folders run together. Before, pytest refused to load them.
- The product check and the documentation agent read the code. Before, they saw only file names, and approved or described things that the code did not do.
- The security stage runs Bandit, which blocks on a finding of medium severity or higher whatever the model says.
- Generated projects get only the services they need. Before, the prompts asked for this app's own stack, so a five-line function came with PostgreSQL, Redis, MinIO and Grafana.
- Rejected work goes to an agent that can change it. Before, it could go back to the agent that only checks.
- A document that holds a code block is saved whole when the model puts a fence around it. Before, it was cut at the first block.
- Generated tests are formatted too, so the generated CI workflow does not fail on them.
- When generated tests fail, the agents see which ones and why. Before, they were only told that the tests did not pass.
- A run stops after three rejections of one stage. Before, any three stopped it, even unrelated ones.
- mypy accepts generated code with several modules that import each other.
- Every product is an installable package, and the app writes its `pyproject.toml`, `.gitignore` and CI workflow. The CI installs the versions of the tools that checked the code here. Before, the workflow could install a file that did not exist.
- The product check writes its own acceptance tests from the request, and the app runs them. A failure rejects the product, whatever the model says. Before, it approved a splitter that got 46 of 500 random trips wrong.
- The app runs the Python examples in a product's documents, and rejects a document whose examples fail.
- In the static analysis stage the tools decide both ways: a model can no longer reject code on taste that every tool accepts.
- The agent that decides who fixes a failure sees the code and the tests. Before, it saw only how many files there were.
- On Google, the agents that write or judge code use a stronger model. Choose it with `GOOGLE_CODE_MODEL`.
- The licence check no longer rejects a document that says "no GPL", or passes a GPL package because "none found" stands elsewhere.
- Libraries get no logging, metrics or tracing, and the dependency document no longer claims a security scan that nobody ran.
- `FALLBACK_LLM_PROVIDER` is empty by default, which means no fallback, whatever the main provider is.
- **Google AI Studio is the default provider** when its key is set. Without it, OpenAI is, and then OpenRouter. `PRIMARY_LLM_PROVIDER` chooses another one. The app does not start without any key.
- Google works as the main provider, and its cost counts towards the budget. Before, it used a model that Google no longer offers, and every call counted as free. Choose the model with `GOOGLE_MODEL`.
- Costs are what OpenRouter charged. Before, any model that the app did not know counted as free, so the budget limit did not apply to it.
- The OpenRouter default model is `deepseek/deepseek-v3.2`, which is paid. OpenRouter no longer offers the earlier default, so real runs failed.
- The API refuses an example `JWT_SECRET_KEY`, and `docker-compose.yml` no longer has a public default for it. Before, anyone who could reach that API could sign their own token. **Generate your own** if the API stops with a message about it.
- Compose uses the model keys from `.env`. Before, it replaced them with empty ones.
- The budget in `.env.example` works. It was named `MAX_MONTHLY_BUDGET`, which the app ignored. **Rename it to `MAX_MONTHLY_BUDGET_USD`** in your own file.
- `docker compose up` works again. MinIO's own images are no longer public, so Compose uses Chainguard's build. The database setup script no longer stops PostgreSQL on its first start.
- `scripts/validate_env.py` refuses example secrets and no longer prints the start of real ones.
- The chat UI requires a login and refuses connections from other websites. Before, any website open in the same browser could start a workflow. **Set `CHAINLIT_PASSWORD` and `CHAINLIT_AUTH_SECRET`**, or it does not start.
- The `latest` Docker tag is the newest full release. Before, alphas took it too.
- The weekly audit fails when it finds a vulnerability or a secret. Before, it reported success either way, and its dependency list was never created.
- Release files are attached to the new release and carry its version. Before, they went to the highest version, named `0.0.0`.
- The LangGraph graph compiles and runs the real agents. Before, it failed on a reserved state field and every node was a stub.
- All `/workflow` routes work. Before, each one returned 500.
- Refresh tokens are no longer accepted as access tokens.
- The Google API key is sent in a header, so it no longer appears in logged URLs.
- `BudgetGuard.reserve_budget_async` works. Before, it always raised an error.
- The cost of rejected work counts towards the budget.
- The chat UI reads the user's answer in the form that Chainlit returns.
- Validation gates reject a missing or unclear verdict.
- A code block without a file name no longer creates a file called `python`.

### Added

- The chat UI lets you choose the models, one for code and one for the rest, from OpenRouter's current list.
- `PLAYGROUND_MODE`: people who use your chat UI bring their own OpenRouter key.
- `GOOGLE_API_KEY` is optional. Without it there is no fallback.
- `python -m src.demo` runs a whole workflow offline.
- Approval gates that pause and resume a workflow, in the API and the chat UI.
- Fallback to the second model provider when the first fails.
- One isolated workspace per workflow.
- Project standards, decision records, `AGENTS.md` and an MIT licence.

### Changed

- `.env` is the only local settings file, for both local runs and Docker Compose. `.env.docker`, `.env.development`, `.env.production` and `.env.test` are no longer read, and `switch-env.ps1` is gone. **Create `.env` from `.env.example`.**
- CI runs each check once per pull request, now with the end-to-end tests. The `staging` branch, the separate Bandit job, the AI release notes and the contributors job are gone.
- The chat UI shows real progress and cost in place of a simulation.
- `POST /workflow/start` returns 202, because the work continues in the background.
- Container ports listen on loopback only, and the API runs one worker.
- Tests run in a temporary directory and no longer write to the repository.
- Dependencies are upgraded past every open security alert, including LangGraph 1.3, FastAPI 0.168 and Chainlit 2.12.
- `langchain`, `langchain-openai`, `langchain-google-genai`, `cryptography` and `safety` are no longer direct dependencies, because nothing needed them. `pip-audit` does the weekly scan.
- `tiktoken` is a declared dependency. Before, it was installed only because another package needed it.
- All other packages, GitHub Actions, commit hooks and Poetry are at their latest versions, except `pip-licenses`, whose 6.0 release makes Poetry hang.
