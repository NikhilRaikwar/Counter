from __future__ import annotations

import asyncio
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Protocol

from pydantic import ValidationError

from app.ai.provider import attempt_schedule, build_chat_model, resolve_provider
from app.config import Settings
from app.domain.policies.prompts import build_extraction_messages
from app.domain.policies.schemas import ExtractionModelOutput, TrustedOfferContext
from app.observability.logging import get_logger

logger = get_logger("counter.extraction")


class PolicyExtractionFailure(Exception):
    """A provider or structured-output failure. Never contains provider text."""


@dataclass(frozen=True, slots=True)
class ExtractionMetadata:
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    fallback_used: bool = False


@dataclass(frozen=True, slots=True)
class ModelExtraction:
    draft: ExtractionModelOutput
    metadata: ExtractionMetadata


class PolicyExtractor(Protocol):
    async def extract(self, offer: TrustedOfferContext, rules_text: str) -> ModelExtraction: ...


class OpenRouterPolicyExtractor:
    """Bounded adapter: primary attempts, then one fallback. Provider is configurable."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider = resolve_provider(settings)

    async def extract(self, offer: TrustedOfferContext, rules_text: str) -> ModelExtraction:
        if not self.provider.api_key:
            raise PolicyExtractionFailure("Policy extraction is unavailable")

        for model_name, fallback_used in attempt_schedule(self.provider):
            try:
                return await self._attempt(model_name, fallback_used, offer, rules_text)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "model_attempt_failed",
                    extra={
                        "provider": self.provider.name,
                        "model": model_name,
                        "fallback": fallback_used,
                        "error_type": type(exc).__name__,
                        "operation": "extract",
                    },
                )
                continue
        raise PolicyExtractionFailure("Policy extraction is unavailable")

    async def _attempt(
        self,
        model_name: str,
        fallback_used: bool,
        offer: TrustedOfferContext,
        rules_text: str,
    ) -> ModelExtraction:
        model = build_chat_model(self.provider, model_name, temperature=0)
        structured = model.with_structured_output(
            ExtractionModelOutput,
            method="json_schema",
            strict=True,
            include_raw=True,
        )
        started = perf_counter()
        result: Any = await structured.ainvoke(build_extraction_messages(offer, rules_text))
        parsed = result.get("parsed") if isinstance(result, dict) else None
        if not isinstance(parsed, ExtractionModelOutput):
            error = result.get("parsing_error") if isinstance(result, dict) else None
            if isinstance(error, ValidationError):
                raise error
            raise PolicyExtractionFailure("Invalid structured model response")
        raw = result.get("raw") if isinstance(result, dict) else None
        usage = getattr(raw, "usage_metadata", None) or {}
        return ModelExtraction(
            draft=parsed,
            metadata=ExtractionMetadata(
                model=model_name,
                latency_ms=round((perf_counter() - started) * 1000),
                prompt_tokens=usage.get("input_tokens"),
                completion_tokens=usage.get("output_tokens"),
                total_tokens=usage.get("total_tokens"),
                fallback_used=fallback_used,
            ),
        )
