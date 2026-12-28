"""Pull requests against a stand-in for GitHub that keeps what it is sent."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from src.api.github import GitHub, GitHubError, PullRequest

TOKEN = "github_pat_only_for_this_test"
WANTED = PullRequest(
    branch="ordo/1234abcd",
    title="Build a splitter",
    body="What was measured",
    files={"split/src/a.py": "x = 1\n", "split/src/__init__.py": ""},
)


class FakeGitHub:
    """One repository, with GitHub's own rules for what may follow what."""

    def __init__(self) -> None:
        self.refs = {"trunk": "c0"}
        self.commits: dict[str, dict[str, Any]] = {"c0": {"tree": "t0"}}
        self.trees: dict[str, dict[str, str]] = {"t0": {"README.md": "old"}}
        self.blobs: dict[str, str] = {}
        self.pulls: list[dict[str, Any]] = []
        self.requests: list[httpx.Request] = []
        self.fail: dict[tuple[str, str], int] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/repos/me/products")
        assert path != request.url.path
        if path.endswith("/"):
            return httpx.Response(400, json={"message": "no such address"})
        key = (request.method, path)
        if status := self.fail.pop(key, None):
            return httpx.Response(status, json={"message": "no"})
        body = json.loads(request.content) if request.content else {}
        code, answer = self.answer(*key, body, request)
        return httpx.Response(code, json=answer)

    def add_tree(self, body: dict[str, Any]) -> str:
        files = dict(self.trees[body["base_tree"]])
        for entry in body["tree"]:
            assert (entry["mode"], entry["type"]) == ("100644", "blob")
            files[entry["path"]] = entry.get("content") or self.blobs[entry["sha"]]
        same = [sha for sha, tree in self.trees.items() if tree == files]
        sha = same[0] if same else f"t{len(self.trees)}"
        self.trees[sha] = files
        return sha

    def answer(
        self, method: str, path: str, body: dict[str, Any], request: httpx.Request
    ) -> tuple[int, Any]:
        match method, path.split("/")[1:]:
            case "GET", []:
                return 200, {"default_branch": "trunk"}
            case "GET", ["git", "ref", "heads", name]:
                return 200, {"object": {"sha": self.refs[name]}}
            case "GET", ["git", "commits", sha]:
                return 200, {"tree": {"sha": self.commits[sha]["tree"]}}
            case "POST", ["git", "blobs"]:
                self.blobs["b0"] = body["content"]
                return 201, {"sha": "b0"}
            case "POST", ["git", "trees"]:
                return 201, {"sha": self.add_tree(body)}
            case "POST", ["git", "commits"]:
                sha = f"c{len(self.commits)}"
                self.commits[sha] = body
                return 201, {"sha": sha}
            case "POST", ["git", "refs"]:
                name = body["ref"].removeprefix("refs/heads/")
                if name in self.refs:
                    return 422, {"message": "Reference already exists"}
                self.refs[name] = body["sha"]
                return 201, {}
            case "PATCH", ["git", "refs", "heads", *name]:
                assert "/".join(name) in self.refs
                self.refs["/".join(name)] = body["sha"]
                return 200, {}
        return self.answer_pulls(method, path, body, request)

    def answer_pulls(
        self, method: str, path: str, body: dict[str, Any], request: httpx.Request
    ) -> tuple[int, Any]:
        match method, path.split("/")[1:]:
            case "POST", ["pulls"]:
                if any(pull["head"] == body["head"] for pull in self.pulls):
                    return 422, {"message": "A pull request already exists"}
                url = f"https://github.com/me/products/pull/{len(self.pulls) + 1}"
                self.pulls.append({**body, "html_url": url})
                return 201, self.pulls[-1]
            case "GET", ["pulls"]:
                head = request.url.params["head"].removeprefix("me:")
                return 200, [pull for pull in self.pulls if pull["head"] == head]
        raise AssertionError(f"Unexpected {method} {path}")


@pytest.fixture
def server() -> FakeGitHub:
    return FakeGitHub()


def client(answer: Callable[[httpx.Request], httpx.Response]) -> GitHub:
    return GitHub("me/products", TOKEN, httpx.MockTransport(answer))


async def test_the_files_arrive_on_a_branch_of_their_own(server: FakeGitHub) -> None:
    url = await client(server).open(WANTED)

    assert url == "https://github.com/me/products/pull/1"
    pull = server.pulls[0]
    assert (pull["head"], pull["base"]) == ("ordo/1234abcd", "trunk")
    commit = server.commits[server.refs["ordo/1234abcd"]]
    assert commit["parents"] == ["c0"]
    assert server.trees[commit["tree"]] == {"README.md": "old", **WANTED.files}
    assert server.refs["trunk"] == "c0"  # The default branch did not move


async def test_the_token_goes_only_into_the_header(server: FakeGitHub) -> None:
    await client(server).open(WANTED)

    for request in server.requests:
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        assert TOKEN not in str(request.url) + request.content.decode()


@pytest.mark.parametrize("step", [("POST", "/git/refs"), ("POST", "/pulls")])
async def test_a_second_try_finishes_what_the_first_began(
    server: FakeGitHub, step: tuple[str, str]
) -> None:
    server.fail[step] = 500
    with pytest.raises(GitHubError, match="error \\(500\\)"):
        await client(server).open(WANTED)

    await client(server).open(WANTED)
    assert len(server.pulls) == 1


async def test_a_pull_request_that_is_open_already_is_found(
    server: FakeGitHub,
) -> None:
    first = await client(server).open(WANTED)
    second = await client(server).open(WANTED)
    assert second == first
    assert len(server.pulls) == 1


async def test_nothing_new_is_not_proposed(server: FakeGitHub) -> None:
    same = PullRequest("ordo/x", "t", "b", {"README.md": "old"})
    with pytest.raises(GitHubError, match="already holds"):
        await client(server).open(same)
    assert list(server.refs) == ["trunk"]


@pytest.mark.parametrize(
    ("status", "reason"),
    [(401, "refused the token"), (403, "may not do this"), (404, "does not show")],
)
async def test_a_refusal_says_what_to_do(
    server: FakeGitHub, status: int, reason: str
) -> None:
    server.fail["GET", ""] = status
    with pytest.raises(GitHubError, match=reason) as error:
        await client(server).open(WANTED)
    assert TOKEN not in str(error.value)


async def test_an_empty_repository_is_explained(server: FakeGitHub) -> None:
    server.fail["GET", "/git/ref/heads/trunk"] = 409
    with pytest.raises(GitHubError, match="empty"):
        await client(server).open(WANTED)


async def test_a_lost_connection_is_not_a_crash() -> None:
    def lost(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(GitHubError, match="did not answer"):
        await client(lost).open(WANTED)
