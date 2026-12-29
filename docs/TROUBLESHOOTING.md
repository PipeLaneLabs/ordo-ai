# Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| Poetry says that Python is not allowed | The project needs Python 3.12 | Install it, then run `poetry env use 3.12` |
| The server does not start and names a missing key | At least one model key is needed | Run `poetry run python scripts/create_env.py`, then put a key in `.env` |
| The server does not start and names the sandbox | Generated code runs only in a sandbox, which needs Linux 6.2 or later | Use Docker or a codespace on Windows and macOS |
| The server does not start and says that the runs file is in use | Only one server can use it | Stop the other server |
| "The web app is not built" or an empty page at port 8000 | The API serves the build of `web/` | Run `npm --prefix web ci && npm --prefix web run build` |
| You cannot sign in | The name and password are `APP_USERNAME` and `APP_PASSWORD` in `.env`; a Codespaces secret of that name wins | Set `APP_PASSWORD` and restart. After five wrong passwords, wait a minute |
| A provider is not in the list of models | Its key is not set, or it did not send a list | Set its key and restart the server |
| A run ends with an error from the provider | The key is wrong, or has no credit left | Read the red line in the **Logs** window. It quotes the provider |
| A run is "interrupted" | The server stopped while it worked | Press **Continue** |
| A run says that it needs a person | The same check rejected the work three times | Read the reasons in the run, then start again with a clearer request |
| The pull request button names two settings | It needs a repository and a token | See [pull requests](operations/deployment.md#pull-requests) |
| `/ready` answers 503 | Its `checks` name the part that does not work | Look at the server's output for the reason |

If this does not help, [open an issue](https://github.com/PipeLaneLabs/ordo-ai/issues) with the version, what you did and what the server printed. Remove keys and personal details first.
