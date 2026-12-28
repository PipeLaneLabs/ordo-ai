"""Open a pull request with GitHub's REST API. It never merges or deletes anything."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from src.exceptions import WorkflowError

logger = structlog.get_logger()

_URL = "https://api.github.com"
_TIMEOUT_SECONDS = 30
_REASONS = {
    401: "GitHub refused the token. It may have expired",
    403: "The token may not do this. It needs write access to contents and pull "
    "requests, and to workflows if the files go into the top folder",
    404: "GitHub does not show this repository to the token",
    409: "The repository is empty. Add a first file to it on GitHub, such as a README",
}


class GitHubError(WorkflowError):
    """Raised with a reason that a person can act on."""


@dataclass(frozen=True)
class PullRequest:
    """What to propose, on a branch of its own."""

    branch: str
    title: str
    body: str
    files: dict[str, str]


class GitHub:
    """One repository, and the token that may change it."""

    def __init__(
        self,
        repository: str,
        token: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Remember where to go; nothing is sent yet.

        Args:
            repository: Owner and name, such as ``octocat/hello``.
            token: Only ever sent to GitHub, in a header.
            transport: Replaces the network in tests.
        """
        self._repository = repository
        self._token = token
        self._transport = transport

    async def open(self, pull_request: PullRequest) -> str:
        """Commit the files on a new branch, and return the pull request's address.

        A second try after a failure uses the same branch again.

        Raises:
            GitHubError: If GitHub refuses or does not answer.
        """
        try:
            async with httpx.AsyncClient(
                base_url=f"{_URL}/repos/{self._repository}",
                timeout=_TIMEOUT_SECONDS,
                transport=self._transport,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            ) as client:
                return await _propose(client, pull_request)
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            logger.warning(
                "github_refused", status=code, path=e.request.url.path, exc_info=True
            )
            raise GitHubError(
                _REASONS.get(code, f"GitHub answered with an error ({code})")
            ) from e
        except (httpx.HTTPError, KeyError, ValueError) as e:
            logger.warning("github_unreachable", exc_info=True)
            raise GitHubError("GitHub did not answer as expected. Try again") from e


async def _propose(client: httpx.AsyncClient, wanted: PullRequest) -> str:
    # An empty path would end the address with a slash, which not every proxy accepts.
    repository = await _call(client, "GET", str(client.base_url).rstrip("/"))
    base = repository["default_branch"]
    head = (await _call(client, "GET", f"/git/ref/heads/{base}"))["object"]["sha"]
    parent = await _call(client, "GET", f"/git/commits/{head}")
    tree = await _call(
        client,
        "POST",
        "/git/trees",
        base_tree=parent["tree"]["sha"],
        tree=[
            {
                "path": path,
                "mode": "100644",
                "type": "blob",
                **await _content(client, text),
            }
            for path, text in sorted(wanted.files.items())
        ],
    )
    if tree["sha"] == parent["tree"]["sha"]:
        raise GitHubError("The repository already holds exactly these files")
    commit = await _call(
        client,
        "POST",
        "/git/commits",
        message=wanted.title,
        tree=tree["sha"],
        parents=[head],
    )
    await _point(client, wanted.branch, commit["sha"])
    return await _pull(client, wanted, base)


async def _content(client: httpx.AsyncClient, text: str) -> dict[str, str]:
    """Send a text with the tree. An empty one needs an object of its own."""
    if text:
        return {"content": text}
    blob = await _call(client, "POST", "/git/blobs", content="", encoding="utf-8")
    return {"sha": blob["sha"]}


async def _point(client: httpx.AsyncClient, branch: str, commit: str) -> None:
    """Make the branch, or move it if an earlier try got this far."""
    try:
        await _call(client, "POST", "/git/refs", ref=f"refs/heads/{branch}", sha=commit)
    except httpx.HTTPStatusError as e:
        if e.response.status_code != httpx.codes.UNPROCESSABLE_ENTITY:
            raise
        path = f"/git/refs/heads/{branch}"
        await _call(client, "PATCH", path, sha=commit, force=True)


async def _pull(client: httpx.AsyncClient, wanted: PullRequest, base: str) -> str:
    """Open the pull request, or find the one that an earlier try opened."""
    try:
        opened = await _call(
            client,
            "POST",
            "/pulls",
            title=wanted.title,
            body=wanted.body,
            head=wanted.branch,
            base=base,
        )
    except httpx.HTTPStatusError as e:
        if e.response.status_code != httpx.codes.UNPROCESSABLE_ENTITY:
            raise
        owner = client.base_url.path.split("/")[2]
        found = await client.get(
            "/pulls", params={"head": f"{owner}:{wanted.branch}", "state": "open"}
        )
        found.raise_for_status()
        if not found.json():
            raise
        opened = found.json()[0]
    return str(opened["html_url"])


async def _call(
    client: httpx.AsyncClient, method: str, path: str, **body: Any
) -> dict[str, Any]:
    response = await client.request(method, path, json=body or None)
    response.raise_for_status()
    result: dict[str, Any] = response.json()
    return result
