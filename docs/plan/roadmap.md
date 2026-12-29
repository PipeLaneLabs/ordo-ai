# Roadmap

The state of the project: it runs whole workflows for small Python tools with Google Gemini. It is an alpha, and is not ready for production.

## Current epic: from request to pull request

Someone describes a feature, watches the agents build it, reviews the changes and gets a GitHub pull request. All of it lands on `dev` first.

1. **New web app** in React and TypeScript, in place of a chat page: live pipeline, code viewer, side-by-side changes, and approval or sending back with comments. **Built** in `web/`. The chat page is removed.
2. **Sandbox** for generated code. **Built** ([ADR-0005](../architecture/adr/0005-sandbox-for-generated-code.md)).
3. **Saved workflows** that survive a restart. **Built** with SQLite instead of PostgreSQL ([ADR-0006](../architecture/adr/0006-saved-runs-in-sqlite.md)).
4. **A GitHub pull request** with the finished code. **Built** ([ADR-0007](../architecture/adr/0007-pull-requests-by-the-app.md)), but not yet used with a real repository.
5. **Published results** for a fixed set of tasks on several real models: success rate, cost and time. **Built** ([results](../results.md)).

## Next

1. Use the pull request button against GitHub itself. The first real pull request had the app's files and text, but was pushed by hand.
2. Try OpenAI with a real key, and measure models from the other providers. The [results](../results.md) are only for Google Gemini.

## Debt register

| ID | Gap | Why it matters |
|---|---|---|
| D-01 | The sandbox does not limit the total disk space, or changes to the permissions of files that belong to the service's user | A hostile reply could fill the disk or disturb the service, but not read its files or connect |
| D-06 | `POST /auth/login` knows one user, from the settings | More people need a user store or an identity provider |
| D-14 | No tool runs or checks the HTML, CSS and JavaScript of a product. The reviewing agents only read them | A page can look wrong or not react although every check passed |
| D-13 | Nothing deletes old runs, their files or their logs | The disk fills slowly |
