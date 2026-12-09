from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import Settings


@dataclass(frozen=True, slots=True)
class ResolvedProvider:
    """OpenAI-compatible chat endpoint selected by configuration.

    Anthropic is reached through its OpenAI-compatibility base URL. That swaps
    the model without a second SDK, and it does not expose native Messages
    features such as extended thinking.
    """

    name: str
    api_key: str | None
    base_url: str
    model: str
    fallback_model: str
    timeout_seconds: float
    primary_attempts: int
    extra_headers: dict[str, str]


def _secret(value: object) -> str | None:
    if value is None:
        return None
    raw = value.get_secret_value() if hasattr(value, "get_secret_value") else str(value)
    stripped = raw.strip()
    return stripped or None


def resolve_provider(settings: Settings) -> ResolvedProvider:
    timeout = settings.model_timeout_seconds or settings.openrouter_timeout_seconds
    attempts = settings.model_primary_attempts
    if settings.model_provider == "openai":
        return ResolvedProvider(
            name="openai",
            api_key=_secret(settings.openai_api_key),
            base_url=str(settings.openai_base_url).rstrip("/"),
            model=settings.openai_model,
            fallback_model=settings.openai_fallback_model,
            timeout_seconds=timeout,
            primary_attempts=attempts,
            extra_headers={},
        )
    if settings.model_provider == "anthropic":
        return ResolvedProvider(
            name="anthropic",
            api_key=_secret(settings.anthropic_api_key),
            base_url=str(settings.anthropic_base_url).rstrip("/"),
            model=settings.anthropic_model,
            fallback_model=settings.anthropic_fallback_model,
            timeout_seconds=timeout,
            primary_attempts=attempts,
            extra_headers={"anthropic-version": "2023-06-01"},
        )
    return ResolvedProvider(
        name="openrouter",
        api_key=_secret(settings.openrouter_api_key),
        base_url=str(settings.openrouter_base_url).rstrip("/"),
        model=settings.openrouter_model,
        fallback_model=settings.openrouter_fallback_model,
        timeout_seconds=timeout,
        primary_attempts=attempts,
        extra_headers={},
    )


def attempt_schedule(provider: ResolvedProvider) -> list[tuple[str, bool]]:
    """Primary model, repeated, then one fallback attempt. Never unbounded."""

    schedule = [(provider.model, False)] * provider.primary_attempts
    schedule.append((provider.fallback_model, True))
    return schedule


def build_chat_model(provider: ResolvedProvider, model_name: str, *, temperature: float) -> Any:
    from langchain_openai import ChatOpenAI

    if not provider.api_key:
        raise RuntimeError("chat model requested without a provider credential")
    kwargs: dict[str, object] = {
        "model": model_name,
        "api_key": provider.api_key,
        "base_url": provider.base_url,
        "timeout": provider.timeout_seconds,
        "max_retries": 0,
        "temperature": temperature,
    }
    if provider.extra_headers:
        kwargs["default_headers"] = provider.extra_headers
    return ChatOpenAI(**kwargs)
