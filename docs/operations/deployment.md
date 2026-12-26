# Deployment

The project is an alpha. This describes running it on one machine and what GitHub Actions does. It has no hosted environment.

## Images

| File | Contents |
|---|---|
| `Dockerfile` | The API. The `production` target runs as a normal user with one worker |
| `Dockerfile.chainlit` | The chat UI's dependencies. The code is mounted, not copied |

Both include the development tools, because the pipeline runs Black, Ruff, mypy and pytest on what it generates. `.dockerignore` allows only `src/` and the dependency files into the build.

## Services in `docker-compose.yml`

All ports listen on `127.0.0.1` only.

| Service | Port | Used by workflows today |
|---|---|---|
| `agent-api` | 8000 | Yes |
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
- `OPENROUTER_API_KEY` must still be set, because the REST API uses it. A placeholder works if you do not use that API.
- **Do not put it on the public internet yet.** Generated code runs without a sandbox (D-01), and everyone shares one login without a limit on attempts.

## GitHub Codespaces

`.devcontainer/devcontainer.json` installs the project, creates `.env` with new secrets and starts the chat UI on port 8080. The UI accepts the address of its own codespace besides `localhost`. Codespaces secrets take precedence over `.env`. The other services are not started, because workflows do not need them.

## GitHub Actions

| Workflow | Runs on | Does |
|---|---|---|
| Baseline CI | Pull requests, `dev`, `main` | Format, lint, types, all tests except benchmarks |
| Docker Check | Pull requests | Builds both images, runs the offline demo in the API image and calls both services |
| Security Gate | Pull requests | Dependency review, secret scan |
| CodeQL | Pull requests, `dev`, `main`, every Monday | Looks for security and quality problems in the code |
| Benchmarks | Every night, pull requests to `main` | Compares speed with earlier results |
| Demo Page | Push to `dev` that changes `src` or `docs/demo` | Records an offline demo run and publishes it on [GitHub Pages](https://pipelanelabs.github.io/ordo-ai/) |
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
