from __future__ import annotations

from functools import lru_cache

from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", "backend/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Counter API"
    environment: str = "development"
    database_url: str = "sqlite+aiosqlite:///./counter.db"
    frontend_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8080")
    backend_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8000")

    openrouter_api_key: SecretStr | None = Field(default=None, repr=False)
    openrouter_model: str = "openai/gpt-5.4-mini"
    openrouter_fallback_model: str = "anthropic/claude-sonnet-4.6"
    openrouter_base_url: AnyHttpUrl = AnyHttpUrl("https://openrouter.ai/api/v1")
    openrouter_timeout_seconds: float = Field(default=20.0, gt=0, le=60)

    # Which OpenAI-compatible endpoint the negotiation and extraction adapters call.
    # openrouter and openai speak the OpenAI Chat Completions API.
    # anthropic uses Anthropic's OpenAI-compatible endpoint, not the native Messages API.
    model_provider: Literal["openrouter", "openai", "anthropic"] = "openrouter"
    model_primary_attempts: int = Field(default=2, ge=1, le=3)
    model_timeout_seconds: float | None = Field(default=None, gt=0, le=60)
    openai_api_key: SecretStr | None = Field(default=None, repr=False)
    openai_model: str = "gpt-4o-mini"
    openai_fallback_model: str = "gpt-4o-mini"
    openai_base_url: AnyHttpUrl = AnyHttpUrl("https://api.openai.com/v1")
    anthropic_api_key: SecretStr | None = Field(default=None, repr=False)
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_fallback_model: str = "claude-3-5-haiku-latest"
    anthropic_base_url: AnyHttpUrl = AnyHttpUrl("https://api.anthropic.com/v1")

    log_level: str = "INFO"
    log_format: Literal["text", "json"] = "text"
    langgraph_checkpoint_path: str = "./counter_graph.db"
    razorpay_key_id: SecretStr | None = Field(default=None, repr=False)
    razorpay_key_secret: SecretStr | None = Field(default=None, repr=False)
    razorpay_webhook_secret: SecretStr | None = Field(default=None, repr=False)
    langsmith_api_key: SecretStr | None = Field(default=None, repr=False)
    langsmith_tracing: bool = False
    langsmith_project: str = "counter-dev"
    demo_offer_seed_enabled: bool = False

    @field_validator("log_level")
    @classmethod
    def require_known_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized

    @field_validator("database_url")
    @classmethod
    def require_async_database_driver(cls, value: str) -> str:
        if not value.startswith(("sqlite+aiosqlite://", "postgresql+asyncpg://")):
            raise ValueError(
                "DATABASE_URL must use an async driver: sqlite+aiosqlite or postgresql+asyncpg"
            )
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [str(self.frontend_url).rstrip("/")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
