from __future__ import annotations

import json
import logging

import pytest
from pydantic import ValidationError

from app.agents.prompts import PROMPT_VERSION, prompt_version
from app.ai.provider import build_chat_model, resolve_provider
from app.config import Settings
from app.observability.logging import JsonFormatter, configure_logging


def test_prompt_version_is_a_content_address() -> None:
    assert PROMPT_VERSION == prompt_version()
    assert PROMPT_VERSION.startswith("p_")
    assert len(PROMPT_VERSION) == 18
    assert prompt_version("planner-a", "composer") != prompt_version("planner-b", "composer")


def test_openrouter_remains_the_default_provider() -> None:
    settings = Settings(openrouter_api_key="or-test", _env_file=None)
    provider = resolve_provider(settings)
    assert provider.name == "openrouter"
    assert provider.api_key == "or-test"
    assert provider.model == "openai/gpt-5.4-mini"
    assert provider.primary_attempts == 2
    assert provider.timeout_seconds == 20.0
    assert "or-test" not in repr(settings)


def test_openai_and_anthropic_are_selectable() -> None:
    openai = resolve_provider(
        Settings(model_provider="openai", openai_api_key="sk-openai", _env_file=None)
    )
    assert openai.name == "openai"
    assert openai.base_url == "https://api.openai.com/v1"
    assert openai.api_key == "sk-openai"
    assert openai.extra_headers == {}

    anthropic = resolve_provider(
        Settings(model_provider="anthropic", anthropic_api_key="sk-ant", _env_file=None)
    )
    assert anthropic.name == "anthropic"
    assert anthropic.base_url == "https://api.anthropic.com/v1"
    assert anthropic.extra_headers["anthropic-version"] == "2023-06-01"


def test_unknown_provider_and_log_level_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(model_provider="local-llama", _env_file=None)
    with pytest.raises(ValidationError):
        Settings(log_level="verbose", _env_file=None)


def test_attempt_budget_is_bounded() -> None:
    with pytest.raises(ValidationError):
        Settings(model_primary_attempts=9, _env_file=None)


def test_json_log_line_carries_trace_id_and_not_the_message_template_fields() -> None:
    record = logging.LogRecord(
        name="counter.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="deal_turn_completed",
        args=(),
        exc_info=None,
    )
    record.trace_id = "abc123"
    record.prompt_version = "p_deadbeef"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "deal_turn_completed"
    assert payload["trace_id"] == "abc123"
    assert payload["prompt_version"] == "p_deadbeef"
    assert payload["logger"] == "counter.test"
    assert "pathname" not in payload


def test_anthropic_client_receives_the_compatibility_endpoint(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class FakeChat:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChat)
    provider = resolve_provider(
        Settings(
            model_provider="anthropic",
            anthropic_api_key="sk-ant",
            model_timeout_seconds=12,
            _env_file=None,
        )
    )
    build_chat_model(provider, provider.model, temperature=0)
    assert captured["base_url"] == "https://api.anthropic.com/v1"
    assert captured["api_key"] == "sk-ant"
    assert captured["timeout"] == 12
    assert captured["max_retries"] == 0
    assert captured["default_headers"] == {"anthropic-version": "2023-06-01"}


def test_configure_logging_accepts_text_and_json() -> None:
    configure_logging("INFO", "text")
    configure_logging("WARNING", "json")
    assert logging.getLogger().level == logging.WARNING
