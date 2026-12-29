# API reference

Base URL: `http://localhost:8000`. The running server also has interactive documentation at `/docs`.

## Authentication

Send an access token with every `/workflow` request:

```
Authorization: Bearer <access token>
```

`POST /auth/login` takes `{"username": "...", "password": "..."}`, with `APP_USERNAME` and `APP_PASSWORD` from the settings, and returns `{"access_token": "...", "expires_in": 43200}` with the `developer` role. Five wrong passwords lock an address for a minute.

For another role, create a token with the same `JWT_SECRET_KEY` that the server uses:

```bash
poetry run python -c "from src.auth.jwt_handler import jwt_service; print(jwt_service.create_access_token('me', ['developer']))"
```

| Role | Start | View | Approve |
|---|---|---|---|
| `admin` | Yes | Yes | Yes |
| `developer` | Yes | Yes | Yes |
| `viewer` | No | Yes | No |

## Workflows

| Method and path | Purpose | Success |
|---|---|---|
| `POST /workflow/start` | Start a workflow in the background | 202 |
| `GET /workflow/{id}/status` | Phase, last agent, progress and spending | 200 |
| `POST /workflow/{id}/approve` | Approve or reject at an approval gate | 200 |
| `GET /workflow/{id}/budget` | Tokens and cost, used and remaining | 200 |
| `GET /workflow` | Every workflow since the server started | 200 |
| `GET /workflow/options` | The providers whose key is set, their models with list prices, and the roles | 200 |
| `GET /workflow/{id}` | The status, and every step with its reasons and tool results | 200 |
| `GET /workflow/{id}/files` | Every version of every file | 200 |
| `GET /workflow/{id}/logs` | Every model call and tool run, also those that still run | 200 |
| `GET /workflow/{id}/logs/{number}` | The full prompt and answer, or what the tool printed | 200 |
| `GET /workflow/{id}/download` | The newest files as a ZIP | 200 |
| `POST /workflow/{id}/send-back` | Return the work to an agent with comments | 200 |
| `POST /workflow/{id}/continue` | Go on with an interrupted workflow | 200 |
| `POST /workflow/{id}/pull-request` | Send finished code to GitHub | 200 |
| `POST /workflow/{id}/stop` | Stop it, so that it spends no more | 200 |

**Start** takes `{"user_request": "Create a function that ..."}` and returns the status object. Add `model` and `code_model` to choose models, and `role_models` for single roles, such as `{"tier_3_engineer": "openai:gpt-6.2-sol"}`. Take the IDs from `/workflow/options`. Send `"demo": true` for the scripted example, which is free and ignores your request.

**Status** returns:

```json
{
  "workflow_id": "6f0c1c0e-7f0e-4a57-9a55-0e6a3c1f2b7d",
  "status": "approval_needed",
  "current_phase": "paused",
  "current_agent": "ProductValidatorAgent",
  "current_tier": 4,
  "progress": 85.7,
  "created_at": "2026-12-25T10:00:00Z",
  "updated_at": "2026-12-25T10:04:10Z",
  "completed_at": null,
  "budget_used_tokens": 26450,
  "budget_used_cost": 0.012,
  "budget_remaining_tokens": 473550,
  "budget_remaining_cost": 19.988
}
```

`status` is one of `pending`, `in_progress`, `approval_needed`, `completed`, `failed`, `rejected`, `cancelled` or `interrupted`. An interrupted workflow was at work when the server stopped. **Continue** starts that stage again.

**Approve** takes `{"decision": "approve"}` or `{"decision": "reject", "reason": "..."}`. A rejection needs a reason and ends the workflow.

**Send back** takes `{"comments": "...", "target": "code"}`. The target `documents` works once they exist. Everything from there on runs again.

**Pull request** takes `{"folder": "slug"}` and returns `{"url": "..."}`. An empty folder means the top one. Asking again returns the same address.

## Errors

Errors have the form `{"detail": "..."}`.

| Status | Meaning |
|---|---|
| 400 | A rejection without a reason |
| 401 | The token is missing, expired or invalid |
| 403 | The role lacks the permission |
| 404 | No such workflow |
| 409 | The workflow is not waiting for this decision, its files are gone, or the pull request settings are missing |
| 502 | GitHub refused, or did not answer. The detail says what to do |
| 422 | The request body or ID is not valid |

## Service endpoints

These need no token: `GET /health`, `GET /ready` and `GET /metrics` (Prometheus). `/ready` answers 503 and names the failing check if saved runs or the sandbox do not work.
