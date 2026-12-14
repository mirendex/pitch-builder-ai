from __future__ import annotations

import httpx
import pytest

from app.services.llm_client import LlmClient, describe_provider_error
from app.services.provider_policy import ProviderNotAllowedError

BASE_URL = "https://openrouter.ai/api/v1"
MESSAGES = [{"role": "user", "content": "hi"}]


def _completion(text: str) -> dict[str, object]:
    return {"choices": [{"message": {"content": text}}]}


def _client(responses: list[httpx.Response], calls: list[httpx.Request]) -> LlmClient:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return responses.pop(0)

    return LlmClient(wait_multiplier=0, transport=httpx.MockTransport(handler))


async def test_retries_rate_limit_and_server_errors() -> None:
    calls: list[httpx.Request] = []
    client = _client(
        [httpx.Response(429), httpx.Response(503), httpx.Response(200, json=_completion("ok"))],
        calls,
    )
    result = await client.create_chat_completion(
        base_url=BASE_URL, api_key="k", model="m", messages=MESSAGES
    )
    assert result == "ok"
    assert len(calls) == 3
    assert calls[0].headers["Authorization"] == "Bearer k"


async def test_does_not_retry_auth_errors() -> None:
    calls: list[httpx.Request] = []
    client = _client([httpx.Response(401), httpx.Response(200, json=_completion("x"))], calls)
    with pytest.raises(httpx.HTTPStatusError):
        await client.create_chat_completion(
            base_url=BASE_URL, api_key="bad", model="m", messages=MESSAGES
        )
    assert len(calls) == 1


async def test_gives_up_after_three_attempts() -> None:
    calls: list[httpx.Request] = []
    client = _client([httpx.Response(500)] * 3, calls)
    with pytest.raises(httpx.HTTPStatusError):
        await client.list_models(base_url=BASE_URL)
    assert len(calls) == 3


async def test_refuses_url_outside_allowlist() -> None:
    calls: list[httpx.Request] = []
    client = _client([httpx.Response(200, json={"data": []})], calls)
    with pytest.raises(ProviderNotAllowedError):
        await client.list_models(base_url="http://169.254.169.254/v1")
    assert calls == []


def test_error_messages_hide_provider_details() -> None:
    request = httpx.Request("POST", f"{BASE_URL}/chat/completions")
    leaked = httpx.Response(401, request=request, text="key sk-or-123 is invalid")
    exc = httpx.HTTPStatusError("401 sk-or-123", request=request, response=leaked)
    message = describe_provider_error(exc)
    assert "sk-or-123" not in message
    assert "API key" in message
    assert describe_provider_error(httpx.ConnectError("refused")) == "Could not reach the provider."
