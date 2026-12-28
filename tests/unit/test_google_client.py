"""GoogleClient: the request that reaches Google, and what its reply costs."""

import functools
import json
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from src.exceptions import LLMProviderError
from src.llm.google_client import GoogleClient
from src.llm.openai_client import OpenAIClient

KEY = "test-google-key"
Google = Callable[..., list[httpx.Request]]
REPLY: dict[str, Any] = {
    "choices": [{"message": {"content": "Hello"}, "finish_reason": "stop"}],
    # 1,000 tokens of thinking are only in the total.
    "usage": {"prompt_tokens": 2000, "completion_tokens": 1000, "total_tokens": 4000},
}


@pytest.fixture
def client() -> GoogleClient:
    settings = SimpleNamespace(google_api_key=KEY, google_model="gemini-3.1-flash-lite")
    made = GoogleClient(settings)  # type: ignore[arg-type]
    made.max_retries = 1
    return made


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> Google:
    """Answer the client's real HTTP requests with one reply, and keep them."""

    def answer(reply: object, status: int = 200) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def handle(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(status, json=reply)

        fake = functools.partial(
            httpx.AsyncClient, transport=httpx.MockTransport(handle)
        )
        monkeypatch.setattr(httpx, "AsyncClient", fake)
        return seen

    return answer


@pytest.mark.asyncio
async def test_request_and_reply(client: GoogleClient, google: Google) -> None:
    seen = google(REPLY)

    response = await client.generate("Hi", max_tokens=500, temperature=0.2)

    assert json.loads(seen[0].content) == {
        "model": "gemini-3.1-flash-lite",
        "messages": [{"role": "user", "content": "Hi"}],
        "max_tokens": 500,
        "temperature": 0.2,
    }
    assert seen[0].headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(seen[0].url), "httpx logs the URL"
    assert (response.content, response.finish_reason) == ("Hello", "stop")


@pytest.mark.asyncio
async def test_thinking_is_charged_as_output(
    client: GoogleClient, google: Google
) -> None:
    google(REPLY)

    response = await client.generate("Hi")

    assert response.tokens_completion == 2000
    assert response.cost_usd == pytest.approx((2000 * 0.25 + 2000 * 1.50) / 1e6)


def test_an_unknown_model_is_never_free(client: GoogleClient) -> None:
    known = client.calculate_cost(1000, 1000)

    assert client.calculate_cost(1000, 1000, "gemini-99") > known > 0


@pytest.mark.asyncio
async def test_a_reply_that_is_all_thinking_is_reported_as_cut_off(
    client: GoogleClient, google: Google
) -> None:
    google({**REPLY, "choices": [{"message": {}, "finish_reason": "length"}]})

    response = await client.generate("Hi")

    assert (response.content, response.finish_reason) == ("", "length")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reply", "status"),
    [
        ({"error": "slow down"}, 429),
        ({"choices": []}, 200),
        ({**REPLY, "choices": [{"message": {}, "finish_reason": "safety"}]}, 200),
        ({**REPLY, "usage": None}, 200),
    ],
)
async def test_unusable_replies_are_errors(
    client: GoogleClient, google: Google, reply: object, status: int
) -> None:
    google(reply, status)

    with pytest.raises(LLMProviderError):
        await client.generate("Hi")


@pytest.mark.asyncio
async def test_newer_models_get_no_temperature(
    client: GoogleClient, google: Google
) -> None:
    seen = google(REPLY)

    await client.generate("Hi", model="gemini-3.8-flash")

    assert "temperature" not in json.loads(seen[0].content)


@pytest.mark.asyncio
async def test_openai_gets_the_fields_that_its_models_accept(google: Google) -> None:
    settings = SimpleNamespace(openai_api_key=KEY, openai_model="gpt-6-luna")
    client = OpenAIClient(settings)  # type: ignore[arg-type]
    seen = google(REPLY)

    response = await client.generate("Hi", max_tokens=500, temperature=0.2)

    assert seen[0].url == "https://api.openai.com/v1/chat/completions"
    assert seen[0].headers["Authorization"] == f"Bearer {KEY}"
    assert json.loads(seen[0].content) == {
        "model": "gpt-6-luna",
        "messages": [{"role": "user", "content": "Hi"}],
        "max_completion_tokens": 500,
        "reasoning_effort": "low",
    }
    assert response.provider == "openai"
    # 2,000 tokens in at $0.10, and 2,000 out at $0.50, per million
    assert response.cost_usd == pytest.approx(0.0012)
