"""Append-only planner cassette. A missing cassette is not a live measurement."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.agents.prompts import PROMPT_VERSION, NegotiationContext
from app.agents.schemas import AgentDecision


def planner_cache_key(context: NegotiationContext, model: str) -> str:
    payload = {
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "temperature": 0,
        "product_name": context.product_name,
        "list_price_paise": context.list_price_paise,
        "current_public_offer_paise": context.current_public_offer_paise,
        "current_round": context.current_round,
        "commercial_rounds_used": context.commercial_rounds_used,
        "can_make_new_concession": context.can_make_new_concession,
        "buyer_offer_paise": context.buyer_offer_paise,
        "best_buyer_offer_paise": context.best_buyer_offer_paise,
        "last_buyer_offer_paise": context.last_buyer_offer_paise,
        "active_counter_required": context.active_counter_required,
        "recommended_counter_paise": context.recommended_counter_paise,
        "concession_reason": context.concession_reason,
        "buyer_message": context.buyer_message,
        "replan_feedback": context.replan_feedback,
        "history": context.history,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def load_cache(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return records
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            clean = line.strip()
            if not clean:
                continue
            record = json.loads(clean)
            records[record["key"]] = record
    return records


def append_cache(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n")


def decision_record(
    *,
    key: str,
    model: str,
    decision: AgentDecision,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    latency_ms: int,
    served_model: str,
) -> dict[str, Any]:
    return {
        "key": key,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "prompt_version": PROMPT_VERSION,
        "requested_model": model,
        "served_model": served_model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": latency_ms,
        "decision": decision.model_dump(mode="json"),
        "source": "live",
    }
