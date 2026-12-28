# Ordo AI: a multi-agent software delivery pipeline

A LangGraph pipeline that takes a feature request through planning, coding, checking and documentation. Fourteen agents work in five tiers. Each result must pass its gate, and rejected work goes back to the agent that has to fix it. A person approves the last steps.

**The idea:** a model is good at writing code and poor at judging its own work. So Black, Ruff, mypy and pytest decide what passes, and the model cannot overrule them.

> **Status: alpha.** It builds small Python tools with Google Gemini: with the default models, all 12 runs of our [latest measurements](docs/results.md) gave a finished and correct product. Six of them were on tasks that the agents were never improved on. With the cheapest model alone, only 1 of 6 did. It is not ready for production. The [roadmap](docs/plan/roadmap.md) lists the known gaps.

## See it run

**[Watch a recorded run](https://pipelanelabs.github.io/ordo-ai/)** in the web app, with nothing to install.

To run the offline demo yourself, you need Python 3.12 and [Poetry](https://python-poetry.org/), but no API key and no services.

```bash
git clone https://github.com/PipeLaneLabs/ordo-ai.git
cd ordo-ai
poetry install
poetry run python -m src.demo
```

Only the model's replies are scripted. The scripted engineer returns a list instead of a string in its first attempt, and the model approves it anyway. mypy does not:

```
  ok  tier_3_engineer
  XX  tier_3_static_analysis: mypy: src/slug.py:11: error: Incompatible return value type (got "list[Any]", expected "str")  [return-value]
  ->  sent back to tier_3_engineer
  ok  tier_3_engineer
  ok  tier_3_static_analysis
  ok  tier_3_quality
  ok  tier_4_security
  ok  tier_4_product
  ||  approval gate before tier_5_docs: demo approves
  ok  tier_5_docs
  ||  approval gate before tier_5_deployment: demo approves
  ok  tier_5_deployment

COMPLETED: coverage 100.0%, 1 rejection, 22,435 estimated tokens
```

## How it works

```mermaid
flowchart LR
    R([Request]) --> T1[Tier 1<br/>Requirements, validation,<br/>architecture]
    T1 --> T2[Tier 2<br/>Plan, dependencies,<br/>infrastructure, observability]
    T2 --> T3[Tier 3<br/>Code, static analysis,<br/>tests]
    T3 --> T4[Tier 4<br/>Security and<br/>product validation]
    T4 --> H{{Person approves}}
    H --> T5[Tier 5<br/>Documentation,<br/>deployment files]
    T5 --> D([Delivered])
    T1 & T2 & T3 & T4 -. rejected .-> T0[Tier 0<br/>Deviation handler]
    T0 -. back to the stage<br/>that must fix it .-> T1 & T2 & T3
    T0 -. third rejection .-> P([Escalated to a person])
```

| Design choice | Reason |
|---|---|
| [Gates fail closed](docs/architecture/adr/0001-gates-fail-closed.md) | A missing or unclear verdict must never let work through |
| [A web app served by the API](docs/architecture/adr/0004-web-app-beside-the-api.md) | One address and login, and a log of every model call and tool run |
| [A sandbox for generated code](docs/architecture/adr/0005-sandbox-for-generated-code.md) | A hostile reply cannot read your files, use the network or reach the app. No sandbox, no run |
| [One workspace per workflow](docs/architecture/adr/0003-workspace-per-workflow.md) | Generated files cannot leave their directory, and tools never see API keys |
| Budget limits on every model call | A loop between agents cannot spend without end |
| The order of stages is data | Adding a stage is one entry in [`PIPELINE`](src/orchestration/nodes.py), not new routing code |
| [A model for each role](docs/architecture/adr/0008-a-model-for-each-role.md) | Google Gemini, OpenAI and OpenRouter work side by side. The app offers only the providers whose key you set |

## Run it in the browser

[Create a codespace](https://codespaces.new/PipeLaneLabs/ordo-ai?ref=dev) to run the web app on GitHub, with nothing installed on your computer. It works from a phone too.

1. GitHub asks for three model keys and `CHAINLIT_PASSWORD`. One key is enough: from [Google AI Studio](https://aistudio.google.com/apikey), [OpenAI](https://platform.openai.com/api-keys) or [OpenRouter](https://openrouter.ai/keys). They are saved as your own [Codespaces secrets](https://github.com/settings/codespaces), which nobody else can use.
2. When the terminal says that the app is available, open port 8000 from the **Ports** tab. Keep that port private.
3. Sign in as `admin` with your password. If you did not set one, it is in the `.env` file of the codespace.

Codespaces uses the free hours of your own GitHub account, so stop the codespace when you finish. The model provider charges for real runs.

## Run it with a real model

```bash
poetry run python scripts/create_env.py   # Then put at least one model key in .env
npm --prefix web ci && npm --prefix web run build   # Needs Node.js 22
poetry run uvicorn src.main:app --port 8000
```

Open `http://localhost:8000` and sign in with `CHAINLIT_USERNAME` and `CHAINLIT_PASSWORD` from `.env`. You see each stage as it runs, every file and what changed between attempts. At each approval you can comment on lines and send the work back. The same server has the [REST API](docs/API_REFERENCE.md).

Under your request you pick one model for planning and another for code, with their prices. The list has only the providers whose key is set. **Customize** gives any role, or a whole tier, a model of its own, also from another provider. Only two Gemini mixes have [published results](docs/results.md), and the app marks the others as not tested. `.env` sets the defaults.

Runs and their logs survive a restart of the server. A run that was at work waits until you press **Continue**.

When a run is finished, one button opens a GitHub pull request with the code. [Set the repository and a token](docs/operations/deployment.md#pull-requests) first.

The older chat interface still works: `poetry run chainlit run src/chainlit_app/app.py --port 8080`. It is a separate process with its own workflows, which it does not save.

**Letting other people use it:** in the chat interface, set `PLAYGROUND_MODE=true`. Each person then enters their own OpenRouter key, which pays for their workflows, and your keys are never used in the chat. Everyone shares one login, so share it only with people you trust.

A real run costs money at your model provider. Generated code runs in a sandbox, without a network and with access to its own project folder only. That needs Linux: on Windows and macOS, use Docker or a codespace.

`docker-compose.yml` also defines PostgreSQL, Redis, MinIO, Prometheus and Grafana. Workflows do not use PostgreSQL or MinIO: runs are saved in one SQLite file ([ADR-0006](docs/architecture/adr/0006-saved-runs-in-sqlite.md)).

## Quality

```bash
poetry run pytest
poetry run black --check . && poetry run ruff check . && poetry run mypy
```

The unit tests cover 87% of `src`, branches included. The integration tests run the real graph and agents, and the API tests use real tokens. CI also builds both Docker images and runs the offline demo inside one, and runs CodeQL, dependency review and secret scanning.

**Built with** Python 3.12, LangGraph, FastAPI, React, TypeScript, Chainlit, Pydantic, structlog and Prometheus.

## Documentation

- [Developer guide](DEVELOPER_GUIDE.md) and [troubleshooting](docs/TROUBLESHOOTING.md)
- [Guide for contributors and coding agents](AGENTS.md)
- [Architecture](docs/architecture/overview.md), [deployment](docs/operations/deployment.md) and [observability](docs/operations/observability.md)
- [Engineering standards](docs/standards/engineering-standards.md)
- [Results](docs/results.md): how often the agents succeed, with what cost and time
- [Roadmap and known gaps](docs/plan/roadmap.md) and [changelog](docs/plan/changelog.md)

## Licence

[MIT](LICENSE)
