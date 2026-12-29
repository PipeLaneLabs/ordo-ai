"""The request that reaches each provider, what its reply costs, and when to retry."""

from __future__ import annotations

import asyncio
import functools
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from src.exceptions import LLMProviderError
from src.llm import openrouter_account
from src.llm.chat_client import ChatClient
from src.llm.google_client import GoogleClient
from src.llm.openai_client import OpenAIClient
from src.llm.openrouter_client import OpenRouterClient
from tests.mocks.scripted_agents import make_settings

# Taken before conftest replaces it for every test.
FETCH_MODELS = openrouter_account.fetch_models
KEY = "test-key-of-the-provider"
CLIENTS = (GoogleClient, OpenAIClient, OpenRouterClient)
USAGE = {"prompt_tokens": 2000, "completion_tokens": 1000, "total_tokens": 4000}
REPLY: dict[str, Any] = {
    "choices": [{"message": {"content": "Hello"}, "finish_reason": "stop"}],
    # 1,000 tokens of thinking are only in the total.
    "usage": USAGE,
}
Answer = Callable[..., list[httpx.Request]]


def make_client(client: type[ChatClient], model: str | None = None) -> ChatClient:
    settings = make_settings(
        google_api_key=KEY, openai_api_key=KEY, openrouter_api_key=KEY
    )
    made: ChatClient = client(settings, model)  # type: ignore[arg-type]
    made.retry_delay = 0
    return made


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> Answer:
    """Answer the real HTTP requests in turn, repeating the last, and keep them."""
    real = httpx.AsyncClient

    def install(*replies: tuple[int, object] | Exception) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def handle(request: httpx.Request) -> httpx.Response:
            now = replies[min(len(seen), len(replies) - 1)]
            seen.append(request)
            if isinstance(now, Exception):
                raise now
            return httpx.Response(now[0], json=now[1])

        fake = functools.partial(real, transport=httpx.MockTransport(handle))
        monkeypatch.setattr(httpx, "AsyncClient", fake)
        return seen

    return install


@pytest.mark.parametrize(
    ("client", "url", "fields"),
    [
        (
            GoogleClient,
            "https://generativelanguage.googleapis.com/v1beta/openai",
            {"model": "gemini-3.1-flash-lite", "max_tokens": 500, "temperature": 0.2},
        ),
        (
            OpenAIClient,
            "https://api.openai.com/v1",
            {
                "model": "gpt-6-luna",
                "max_completion_tokens": 500,
                "reasoning_effort": "low",
            },
        ),
        (
            OpenRouterClient,
            "https://openrouter.ai/api/v1",
            {"model": "deepseek/deepseek-v3.2", "max_tokens": 500, "temperature": 0.2},
        ),
    ],
)
async def test_each_provider_gets_the_fields_it_accepts(
    client: type[ChatClient], url: str, fields: dict[str, Any], answer: Answer
) -> None:
    [request] = [answer((200, REPLY))]

    response = await make_client(client).generate(
        "Hi", max_tokens=500, temperature=0.2, stop=["END"]
    )

    assert request[0].url == f"{url}/chat/completions"
    assert json.loads(request[0].content) == {
        **fields,
        "messages": [{"role": "user", "content": "Hi"}],
        "stop": ["END"],
    }
    assert request[0].headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request[0].url), "httpx logs the URL"
    assert (response.content, response.finish_reason) == ("Hello", "stop")
    assert response.tokens_used == 4000


async def test_newer_google_models_get_no_temperature(answer: Answer) -> None:
    seen = answer((200, REPLY))
    await make_client(GoogleClient).generate("Hi", model="gemini-3.8-flash")
    assert "temperature" not in json.loads(seen[0].content)


@pytest.mark.parametrize(
    ("client", "price_in", "price_out"),
    [
        (GoogleClient, 0.25, 1.50),
        (OpenAIClient, 0.10, 0.50),
        (OpenRouterClient, 0.27, 1.10),
    ],
)
async def test_thinking_is_charged_as_output(
    client: type[ChatClient], price_in: float, price_out: float, answer: Answer
) -> None:
    answer((200, REPLY))
    response = await make_client(client).generate("Hi")
    assert response.tokens_completion == 2000
    assert response.cost_usd == pytest.approx(2000 * (price_in + price_out) / 1e6)


@pytest.mark.parametrize("cost", [0, 0.0123])
async def test_openrouter_says_what_it_charged(cost: float, answer: Answer) -> None:
    answer((200, {**REPLY, "usage": {**USAGE, "cost": cost}}))
    response = await make_client(OpenRouterClient).generate("Hi")
    assert response.cost_usd == cost


@pytest.mark.parametrize("client", CLIENTS)
def test_an_unknown_model_is_never_free(client: type[ChatClient]) -> None:
    made = make_client(client)
    known = made.calculate_cost(1000, 1000)
    assert made.calculate_cost(1000, 1000, "unknown-99") > known > 0


@pytest.mark.parametrize("client", CLIENTS)
async def test_a_reply_that_is_all_thinking_was_cut_off(
    client: type[ChatClient], answer: Answer
) -> None:
    answer((200, {**REPLY, "choices": [{"message": {}, "finish_reason": "length"}]}))
    response = await make_client(client).generate("Hi")
    assert (response.content, response.finish_reason) == ("", "length")


@pytest.mark.parametrize("client", CLIENTS)
@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        {"choices": []},
        {**REPLY, "choices": [{"message": {}, "finish_reason": "safety"}]},
        {**REPLY, "choices": [{"message": None}]},
        {**REPLY, "usage": None},
        {**REPLY, "usage": {}},
    ],
)
async def test_an_unusable_reply_is_an_error(
    client: type[ChatClient], body: object, answer: Answer
) -> None:
    answer((200, body))
    with pytest.raises(LLMProviderError):
        await make_client(client).generate("Hi")


@pytest.mark.parametrize("status", [408, 429, 500, 503])
async def test_a_passing_fault_is_tried_again(status: int, answer: Answer) -> None:
    seen = answer((status, {}), httpx.ConnectError("down"), (200, REPLY))
    response = await make_client(GoogleClient).generate("Hi")
    assert response.content == "Hello"
    assert len(seen) == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_a_refusal_is_not_repeated(status: int, answer: Answer) -> None:
    seen = answer((status, {"error": "Wrong key"}))
    with pytest.raises(LLMProviderError, match="Wrong key"):
        await make_client(GoogleClient).generate("Hi")
    assert len(seen) == 1


async def test_the_last_try_ends_with_the_reason(answer: Answer) -> None:
    seen = answer((503, {"error": "Overloaded"}))
    client = make_client(GoogleClient)
    with pytest.raises(LLMProviderError, match="failed after 4") as error:
        await client.generate("Hi")
    assert len(seen) == client.max_retries == 4
    assert error.value.details["status_code"] == 503
    # The logs of the run show this text.
    assert "Overloaded" in str(error.value)


async def test_a_call_that_hangs_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    async def hang(*_args: object, **_kwargs: object) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(httpx.AsyncClient, "post", hang)
    client = make_client(GoogleClient)
    client.timeout_seconds, client.max_retries = 0.01, 2  # type: ignore[assignment]
    with pytest.raises(LLMProviderError, match="failed after 2 tries: TimeoutError"):
        await client.generate("Hi")


async def test_a_busy_model_gets_more_than_a_minute(
    monkeypatch: pytest.MonkeyPatch, answer: Answer
) -> None:
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    answer((503, {}), (429, {}), (503, {}), (200, REPLY))
    client = GoogleClient(make_settings(google_api_key=KEY))
    monkeypatch.setattr("src.llm.base_client.asyncio.sleep", wait)

    assert (await client.generate("Hi")).content == "Hello"
    assert waits == [5, 20, 60]


async def test_each_wait_is_longer_up_to_a_minute(
    monkeypatch: pytest.MonkeyPatch, answer: Answer
) -> None:
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    answer((500, {}))
    client = make_client(GoogleClient)
    client.retry_delay, client.backoff_factor, client.max_retries = 10, 2, 6
    monkeypatch.setattr("src.llm.base_client.asyncio.sleep", wait)
    with pytest.raises(LLMProviderError):
        await client.generate("Hi")
    assert waits == [10, 20, 40, 60, 60]


def entry(model_id: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": model_id,
        "name": model_id.upper(),
        "context_length": 64_000,
        "architecture": {"output_modalities": ["text"]},
        "pricing": {"prompt": "0.00000026", "completion": "0.00000038"},
        **changes,
    }


async def test_only_models_that_can_do_the_work_are_listed(answer: Answer) -> None:
    unknown_price = {"prompt": "-1", "completion": "-1"}
    models = [
        entry("b/paid"),
        entry("a/free", pricing={"prompt": "0", "completion": "0"}),
        entry("a/slow:batch"),
        entry("a/router", pricing=unknown_price),
        entry("a/small", context_length=63_999),
        entry("a/no-context", context_length=None),
        entry("a/image", architecture={"output_modalities": ["image"]}),
    ]
    answer((200, {"data": models}))

    free, paid = await FETCH_MODELS()

    assert (free.id, free.price_in, free.price_out) == ("a/free", 0, 0)
    assert paid.id == "b/paid"
    assert (paid.price_in, paid.price_out) == pytest.approx((0.26, 0.38))


@pytest.mark.parametrize(
    "given",
    [(500, {}), (200, {}), (200, {"data": [{"id": "x"}]}), httpx.ConnectError("down")],
)
async def test_the_app_works_without_the_list(given: Any, answer: Answer) -> None:
    answer(given)
    assert await FETCH_MODELS() == []
