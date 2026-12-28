# ADR-0007: The app opens the pull request, not an agent

**Status:** accepted, 2026-12-27

## Context

The last step of the epic takes finished code to GitHub. The commit agent would let a model write the commit and run `git` in the workspace. It would also need the credentials there, next to generated code.

## Decision

- A person presses **Open a pull request** on a finished run. The API then uses GitHub's REST API. No model and no `git` command takes part, and the token never reaches the workspace.
- The repository and the token come from the settings, not from the browser: `PULL_REQUEST_REPOSITORY` and `PULL_REQUEST_TOKEN`. GitHub sets `GITHUB_TOKEN` and `GITHUB_REPOSITORY` itself in a codespace, where they mean this app's own repository, so the names differ.
- The files go into a folder that the person chooses, on a new branch `ordo/<run>`. The app never merges, never deletes and never writes to another branch.
- **Nothing that a model wrote goes into `.github`,** because GitHub runs it with rights in the repository. The one file from there is the workflow that the app itself writes, and only in the top folder, where it works.
- The description is put together from measured results. The request is shown as code, so that it mentions nobody and closes no issue.

## Consequences

- One server serves one repository.
- If the repository has its own workflows, they run the generated code on the pull request, outside this app's sandbox. Use a repository whose workflows have no secrets.
- A failure can leave a branch behind. The next try uses it again.
- The commit agent was not needed any more, and is removed.
