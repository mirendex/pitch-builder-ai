"""Which LLM endpoints the backend is willing to call.

The client sends a base URL with every request. Without a check, anyone who can
reach the API could make the server issue requests to arbitrary hosts, including
internal ones (SSRF). Only base URLs on the allowlist are accepted.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit, urlunsplit

DEFAULT_ALLOWED_BASE_URLS = (
    "https://openrouter.ai/api/v1",
    "http://localhost:11434/v1",
    "http://127.0.0.1:11434/v1",
)

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1"}


class ProviderNotAllowedError(ValueError):
    pass


def normalize_base_url(base_url: str) -> str:
    parts = urlsplit(base_url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ProviderNotAllowedError("Base URL must be an absolute http(s) URL.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ProviderNotAllowedError(
            "Base URL must not contain credentials, a query or a fragment."
        )
    netloc = parts.hostname.lower() + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path.rstrip("/"), "", ""))


def allowed_base_urls() -> set[str]:
    raw = os.getenv("LLM_ALLOWED_BASE_URLS")
    values = raw.split(",") if raw else DEFAULT_ALLOWED_BASE_URLS
    return {normalize_base_url(value) for value in values if value.strip()}


def resolve_base_url(base_url: str) -> str:
    """Check the base URL against the allowlist and return the URL to call.

    When the backend runs in Docker, "localhost" is the container itself. Set
    LLM_LOCALHOST_ALIAS=host.docker.internal to reach a model server (Ollama)
    on the host while the browser keeps using http://localhost:11434/v1.
    """
    normalized = normalize_base_url(base_url)
    if normalized not in allowed_base_urls():
        raise ProviderNotAllowedError(
            "This provider URL is not allowed. Add it to LLM_ALLOWED_BASE_URLS on the server."
        )

    alias = os.getenv("LLM_LOCALHOST_ALIAS", "").strip()
    parts = urlsplit(normalized)
    if alias and parts.hostname in _LOOPBACK_HOSTS:
        netloc = alias + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    return normalized
