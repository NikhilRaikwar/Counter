"""Live planner calls, with a cassette so a later run does not need the key."""

from __future__ import annotations

import os
from pathlib import Path

from app.agents.model import (
    NegotiationFailure,
    NegotiationMetadata,
    NegotiationProposal,
    OpenRouterNegotiationModel,
)
from app.agents.prompts import NegotiationContext
from app.agents.schemas import AgentDecision, SafeOutcome
from app.config import Settings
from app.observability.logging import get_logger
from evals.cassette import (
    append_cache,
    decision_record,
    load_cache,
    planner_cache_key,
)

logger = get_logger("counter.eval")


class CacheMiss(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def live_settings() -> Settings | None:
    """Build settings from EVAL_* or the process environment. Never prints secrets."""

    eval_key = os.environ.get("EVAL_API_KEY", "").strip()
    if eval_key:
        model = (
            os.environ.get("EVAL_MODEL")
            or os.environ.get("OPENROUTER_MODEL")
            or "openai/gpt-4o-mini"
        )
        base = (
            os.environ.get("EVAL_BASE_URL")
            or os.environ.get("OPENROUTER_BASE_URL")
            or "https://openrouter.ai/api/v1"
        )
        fallback = os.environ.get("EVAL_FALLBACK_MODEL") or model
        return Settings(
            _env_file=None,
            model_provider="openrouter",
            openrouter_api_key=eval_key,
            openrouter_model=model,
            openrouter_fallback_model=fallback,
            openrouter_base_url=base,
            model_primary_attempts=1,
            model_timeout_seconds=float(os.environ.get("MODEL_TIMEOUT_SECONDS") or 45),
        )
    settings = Settings(_env_file=None)
    from app.ai.provider import resolve_provider

    if resolve_provider(settings).api_key:
        if os.environ.get("EVAL_MODEL"):
            model = os.environ["EVAL_MODEL"]
            if settings.model_provider == "openai":
                settings = settings.model_copy(update={"openai_model": model, "openai_fallback_model": model})
            elif settings.model_provider == "anthropic":
                settings = settings.model_copy(
                    update={"anthropic_model": model, "anthropic_fallback_model": model}
                )
            else:
                settings = settings.model_copy(
                    update={"openrouter_model": model, "openrouter_fallback_model": model}
                )
        return settings.model_copy(update={"model_primary_attempts": 1})
    return None


class CachingPlanner:
    """Replay a recorded proposal, or call the provider and append it."""

    def __init__(
        self,
        *,
        inner: OpenRouterNegotiationModel | None,
        cache_path: Path,
        refresh: bool,
        model_name: str | None = None,
    ) -> None:
        self.inner = inner
        self.cache_path = cache_path
        self.refresh = refresh
        self.cache = load_cache(cache_path)
        self.misses = 0
        self.hits = 0
        self.recorded = 0
        # The cassette key hashes the requested model id. Replay has no client,
        # so the id has to come from the manifest. The placeholder "recorded"
        # matches nothing that was written during a live run.
        if inner is not None:
            self.model_name = inner.provider.model
        elif model_name:
            self.model_name = model_name
        else:
            self.model_name = "recorded"

    async def propose(self, context: NegotiationContext) -> NegotiationProposal:
        key = planner_cache_key(context, self.model_name)
        cached = self.cache.get(key)
        if cached is not None and not self.refresh:
            self.hits += 1
            decision = AgentDecision.model_validate(cached["decision"])
            return NegotiationProposal(
                decision=decision,
                metadata=NegotiationMetadata(
                    model=str(cached.get("served_model") or self.model_name),
                    latency_ms=int(cached.get("latency_ms") or 0),
                    prompt_tokens=cached.get("prompt_tokens"),
                    completion_tokens=cached.get("completion_tokens"),
                    total_tokens=(
                        (cached.get("prompt_tokens") or 0) + (cached.get("completion_tokens") or 0)
                    ),
                ),
            )
        if self.inner is None:
            self.misses += 1
            raise CacheMiss(key)
        proposal = await self.inner.propose(context)
        record = decision_record(
            key=key,
            model=self.model_name,
            decision=proposal.decision,
            prompt_tokens=proposal.metadata.prompt_tokens,
            completion_tokens=proposal.metadata.completion_tokens,
            latency_ms=proposal.metadata.latency_ms,
            served_model=proposal.metadata.model,
        )
        append_cache(self.cache_path, record)
        self.cache[key] = record
        self.recorded += 1
        return proposal

    async def compose(self, context: NegotiationContext, safe_outcome: SafeOutcome) -> str:
        del context, safe_outcome
        return "Recorded planner. Composer text is not part of the gate measurement."


def credential_status() -> str:
    if live_settings() is None:
        return "missing"
    return "present"


def explain_missing_credentials() -> str:
    return (
        "No live model credential is configured. Set OPENROUTER_API_KEY, "
        "OPENAI_API_KEY with MODEL_PROVIDER=openai, ANTHROPIC_API_KEY with "
        "MODEL_PROVIDER=anthropic, or EVAL_API_KEY plus EVAL_BASE_URL for any "
        "OpenAI-compatible endpoint. This process did not call a model and "
        "did not invent live metrics."
    )


__all__ = [
    "CacheMiss",
    "CachingPlanner",
    "NegotiationFailure",
    "credential_status",
    "explain_missing_credentials",
    "live_settings",
    "logger",
]
