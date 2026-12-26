# API reference

Base URL: `http://localhost:8000`. The running server also has interactive documentation at `/docs`.

## Authentication

Send an access token with every `/workflow` request:

```
Authorization: Bearer <access token>
```

There is no login endpoint yet. For development, create a token with the same `JWT_SECRET_KEY` that the server uses:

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

**Start** takes `{"user_request": "Create a function that ..."}` and returns the status object.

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

`status` is one of `pending`, `in_progress`, `approval_needed`, `completed`, `failed`, `rejected` or `cancelled`.

**Approve** takes `{"decision": "approve"}` or `{"decision": "reject", "reason": "..."}`. A rejection needs a reason and ends the workflow.

## Errors

Errors have the form `{"detail": "..."}`.

| Status | Meaning |
|---|---|
| 400 | A rejection without a reason |
| 401 | The token is missing, expired or invalid |
| 403 | The role lacks the permission |
| 404 | No such workflow, or the server restarted since it began |
| 409 | The workflow is not waiting for approval |
| 422 | The request body or ID is not valid |

## Service endpoints

These need no token: `GET /health`, `GET /ready` and `GET /metrics` (Prometheus).
