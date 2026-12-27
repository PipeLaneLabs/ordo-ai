# Operations and security standards

## 1. Secrets

- Secrets come from environment variables, loaded by `src/config.py`. Never commit an `.env` file other than `.env.example`.
- Never put a secret in a URL, log line, exception message or test snapshot. HTTP libraries log URLs, so send API keys in headers.
- Rotate a key at once if it may have leaked. Deleting the commit is not enough.

## 2. Untrusted input

Requests, model replies and generated code are all untrusted.

- Resolve every generated path with `Workspace.resolve`, which refuses paths outside the workflow's directory.
- Run tools only with `Workspace.run`: a sandbox, no shell, a timeout, and an environment without secrets.
- The sandbox fails closed: without it, no tool runs and no workflow starts. Give a tool more rights only with a decision record and a test in `tests/unit/test_sandbox.py`.
- **Known limit:** a kernel fault could defeat the sandbox. Run the service in a container and do not give it valuable credentials. See the [roadmap](../plan/roadmap.md), D-01.
- Use parameterized SQL only.

## 3. Access control

- Every route outside `/health`, `/ready`, `/metrics` and `/` uses `Depends(require("<permission>"))`.
- A missing, expired or invalid token gives 401. A valid token without the permission gives 403.
- A refresh token is never accepted as an access token.
- Permissions are defined once, in `src/auth/rbac.py`.
- Test each new route without a token and with a role that lacks the permission.

## 4. Network exposure

Services listen on loopback by default. Exposing one to a network needs TLS and authentication in front of it, and new passwords in place of the development ones in `docker-compose.yml`.

## 5. Cost

- Every model call goes through `BudgetGuard`. Work that is rejected still counts.
- A workflow stops when it reaches `MAX_TOKENS_PER_WORKFLOW` or the stage limit.

## 6. Observability

- Log through structlog, with event names such as `stage_rejected` and the `workflow_id`.
- Log at `error` only when someone must act.
- Every model call and tool run goes through `BaseAgent._call_llm` or `Workspace.run`, which record it for the log window.
- A metric that nothing records is misleading. Remove it, or record it.

## 7. Approvals

Commits, pushes, deployments and other effects outside the workspace need a person's approval. The app opens a pull request only when a person presses the button, and never merges one.
