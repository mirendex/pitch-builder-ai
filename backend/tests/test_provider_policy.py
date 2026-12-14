from __future__ import annotations

import pytest

from app.services.provider_policy import ProviderNotAllowedError, resolve_base_url


@pytest.mark.parametrize(
    "base_url",
    [
        "https://openrouter.ai/api/v1",
        "https://openrouter.ai/api/v1/",
        "HTTP://LOCALHOST:11434/v1",
    ],
)
def test_default_allowlist_accepts_known_providers(base_url: str, monkeypatch) -> None:
    monkeypatch.delenv("LLM_ALLOWED_BASE_URLS", raising=False)
    monkeypatch.delenv("LLM_LOCALHOST_ALIAS", raising=False)
    assert resolve_base_url(base_url) == base_url.lower().rstrip("/")


@pytest.mark.parametrize(
    "base_url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://localhost:8000/api/v1",
        "http://backend:8000",
        "https://openrouter.ai.evil.example/api/v1",
        "https://user:pass@openrouter.ai/api/v1",
        "https://openrouter.ai/api/v1?x=1",
        "file:///etc/passwd",
        "openrouter.ai/api/v1",
    ],
)
def test_other_urls_are_rejected(base_url: str, monkeypatch) -> None:
    monkeypatch.delenv("LLM_ALLOWED_BASE_URLS", raising=False)
    with pytest.raises(ProviderNotAllowedError):
        resolve_base_url(base_url)


def test_allowlist_comes_from_env(monkeypatch) -> None:
    monkeypatch.setenv("LLM_ALLOWED_BASE_URLS", "https://api.example.com/v1")
    assert resolve_base_url("https://api.example.com/v1") == "https://api.example.com/v1"
    with pytest.raises(ProviderNotAllowedError):
        resolve_base_url("https://openrouter.ai/api/v1")


def test_localhost_alias_for_docker(monkeypatch) -> None:
    monkeypatch.delenv("LLM_ALLOWED_BASE_URLS", raising=False)
    monkeypatch.setenv("LLM_LOCALHOST_ALIAS", "host.docker.internal")
    assert resolve_base_url("http://localhost:11434/v1") == "http://host.docker.internal:11434/v1"
    assert resolve_base_url("https://openrouter.ai/api/v1") == "https://openrouter.ai/api/v1"
