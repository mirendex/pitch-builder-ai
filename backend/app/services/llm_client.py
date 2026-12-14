from __future__ import annotations

from typing import Any, cast

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.services.provider_policy import resolve_base_url

MAX_ATTEMPTS = 3
RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_STATUS
    return isinstance(exc, httpx.TransportError)


def describe_provider_error(exc: BaseException) -> str:
    """A short message that is safe to show to the user.

    Provider errors can echo request ids, account details or the request body,
    so the raw text stays in the server log.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in {401, 403}:
            return "The provider rejected the API key."
        if code == 404:
            return "The provider does not know this model or endpoint."
        if code == 429:
            return "The provider is rate limiting requests. Try again in a minute."
        return f"The provider returned HTTP {code}."
    if isinstance(exc, httpx.TransportError):
        return "Could not reach the provider."
    return "The model did not return a usable answer."


class LlmClient:
    def __init__(
        self,
        *,
        max_attempts: int = MAX_ATTEMPTS,
        wait_multiplier: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._transport = transport
        self._retrying: dict[str, Any] = {
            "stop": stop_after_attempt(max_attempts),
            "wait": wait_exponential(multiplier=wait_multiplier, max=10),
            "retry": retry_if_exception(_is_retryable),
            "reraise": True,
        }

    async def create_chat_completion(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model: str,
        messages: list[dict[str, str]],
    ) -> str:
        url = f"{resolve_base_url(base_url)}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
        }

        body: Any = None
        async with httpx.AsyncClient(timeout=90.0, transport=self._transport) as client:
            async for attempt in AsyncRetrying(**self._retrying):
                with attempt:
                    response = await client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
                    body = response.json()

        content = cast(object, body["choices"][0]["message"]["content"])
        if not isinstance(content, str):
            raise ValueError("Provider returned a non-string chat completion content payload.")
        return content

    async def list_models(self, *, base_url: str) -> list[dict[str, Any]]:
        url = f"{resolve_base_url(base_url)}/models"
        body: Any = None
        async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
            async for attempt in AsyncRetrying(**self._retrying):
                with attempt:
                    response = await client.get(url)
                    response.raise_for_status()
                    body = response.json()

        models = cast(object, body.get("data", []))
        if not isinstance(models, list):
            raise ValueError("Provider returned an unexpected models payload.")
        return cast(list[dict[str, Any]], models)
