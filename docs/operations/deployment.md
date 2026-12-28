# Deployment

The project is an alpha. This describes running it on one machine and what GitHub Actions does. It has no hosted environment.

## Images

| File | Contents |
|---|---|
| `Dockerfile` | The API and the web app. The `production` target runs as a normal user with one worker |
| `Dockerfile.chainlit` | The chat UI's dependencies. The code is mounted, not copied |

Both include the development tools, because the pipeline runs Black, Ruff, mypy and pytest on what it generates. `.dockerignore` allows only `src/`, `web/` and the dependency files into the build.

## Services in `docker-compose.yml`

All ports listen on `127.0.0.1` only.

| Service | Port | Used by workflows today |
|---|---|---|
| `agent-api`, with the web app | 8000 | Yes |
| `agent-ui` | 8080 | Yes |
| `postgres` | 5432 | No, readiness check only |
| `redis` | 6379 | No, readiness check only |
| `minio` | 9000, 9001 | No, readiness check only |
| `prometheus` | 9090 | Scrapes `/metrics` on the API |
| `grafana` | 3000 | Shows what Prometheus collects |

Compose reads `.env`, the same file as local runs. Create it from `.env.example`. Compose sets the container host names itself. The passwords in the compose file are for local development only.

### Playground mode

`PLAYGROUND_MODE=true` makes the chat UI ask each user for their own OpenRouter key.

- The key is checked with OpenRouter before a workflow starts. It stays in that user's browser and in the server's memory, and never goes into a chat message or a log.
- Only that key is used. There is no Google fallback, and each workflow has its own budget.
- The REST API and the web app still use your own model keys. You can leave them out if you do not use those.
- **Do not put it on the public internet yet.** Everyone shares one login without a limit on attempts.

## The sandbox

Generated code runs in a [sandbox](../architecture/adr/0005-sandbox-for-generated-code.md). It needs Linux 6.2 or later and an x86-64 or ARM64 processor, but no root and no extra container rights: Docker's default settings work. The app does not start where the sandbox cannot run, and says why.

On Windows and macOS, use Docker or a codespace. `SANDBOX=off` runs generated code without protection: it can then read your files and use your network. Production refuses that setting.

## Saved runs

The API keeps its runs in the file `RUNS_DATABASE` (default `generated_artifacts/runs.db`), beside the files that the agents wrote. Back up the whole `generated_artifacts` directory while the server is stopped. A run cannot go on without its files.

After a restart, runs that waited for approval still wait. A run that was at work is shown as interrupted until somebody continues or stops it. Only one server can use the file: a second one does not start. The chat UI does not save its runs.

## Pull requests

The button on a finished run needs two settings:

- `PULL_REQUEST_REPOSITORY`: `owner/name` of a repository that has at least one commit.
- `PULL_REQUEST_TOKEN`: a [fine-grained token](https://github.com/settings/personal-access-tokens/new) for that repository only, with read and write access to **Contents** and **Pull requests**. Add **Workflows** if you send files into the top folder.

Workflows of that repository run the generated code outside the sandbox. Choose one without secrets ([ADR-0007](../architecture/adr/0007-pull-requests-by-the-app.md)).

## GitHub Codespaces

`.devcontainer/devcontainer.json` installs the project, creates `.env` with new secrets builds the web app and starts it on port 8000. Codespaces secrets take precedence over `.env`. The other services are not started, because workflows do not need them.

## GitHub Actions

| Workflow | Runs on | Does |
|---|---|---|
| Baseline CI | Pull requests, `dev`, `main` | Format, lint, types, all tests except benchmarks, and the same for the web app |
| Docker Check | Pull requests | Builds both images, runs the offline demo in the API image and calls both services |
| Security Gate | Pull requests | Dependency review, secret scan |
| CodeQL | Pull requests, `dev`, `main`, every Monday | Looks for security and quality problems in the code |
| Benchmarks | Every night, pull requests to `main` | Compares speed with earlier results |
| Demo Page | Push to `dev` that changes `web` | Publishes the web app with the recorded run in `web/demo` on [GitHub Pages](https://pipelanelabs.github.io/ordo-ai/) |
| Weekly Security Audit | Every Monday | `pip-audit`, a scan of the API image, dependency list, secrets in the whole history |
| Semantic Release | Push to `dev`, `main` | Tags a version and creates a GitHub release |
| Publish to GHCR | A published release | Pushes the API image |

## Secrets

Local runs and Compose read one `.env` file, which Git ignores. Workflows read GitHub's repository secrets, which nobody can read back, so they do not replace `.env`.

| GitHub secret | Used for | Required |
|---|---|---|
| `BOT_APP_ID`, `BOT_PRIVATE_KEY` | The bot that creates releases | Yes |
| `CODECOV_TOKEN` | Coverage upload | No |

CI uses fake values for everything else. Add a secret only when a workflow needs it.
