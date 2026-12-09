from __future__ import annotations

import asyncio
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Any
import httpx

from app.observability.pricing import calculate_token_cost


@dataclass
class NegotiationSpan:
    name: str
    duration_ms: float
    start_time: float
    end_time: float
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class TurnTrace:
    trace_id: str
    deal_id: str
    turn_sequence: int
    spans: list[NegotiationSpan] = field(default_factory=list)
    model: str = "unconfigured"
    prompt_version: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    total_latency_ms: float = 0.0
    cost_data: dict[str, Any] = field(default_factory=dict)

    def add_span(
        self,
        name: str,
        duration_ms: float,
        attributes: dict[str, Any] | None = None,
        status: str = "ok",
    ) -> None:
        now = time.time()
        self.spans.append(
            NegotiationSpan(
                name=name,
                duration_ms=round(duration_ms, 2),
                start_time=now - (duration_ms / 1000.0),
                end_time=now,
                status=status,
                attributes=attributes or {},
            )
        )


# In-memory session trace repository keyed by deal_id
_DEAL_TRACES: dict[str, list[TurnTrace]] = {}


def record_turn_trace(trace: TurnTrace) -> None:
    if trace.deal_id not in _DEAL_TRACES:
        _DEAL_TRACES[trace.deal_id] = []
    _DEAL_TRACES[trace.deal_id].append(trace)

    # Phoenix export is opt-in. A missing collector must not add latency to a turn.
    if os.environ.get("COUNTER_PHOENIX_URL"):
        try:
            asyncio.create_task(_dispatch_to_phoenix(trace))
        except RuntimeError:
            pass


def get_deal_telemetry(deal_id: str) -> dict[str, Any]:
    traces = _DEAL_TRACES.get(deal_id, [])
    if not traces:
        return {
            "deal_id": deal_id,
            "available": False,
            "turns_count": 0,
            "message": "Telemetry unavailable (no active Phoenix trace or turns recorded)",
        }

    total_tokens = sum(t.total_tokens for t in traces)
    total_cost_usd = sum(t.cost_data.get("cost_usd", 0.0) for t in traces)
    total_cost_inr = sum(t.cost_data.get("cost_inr", 0.0) for t in traces)
    total_latency = sum(t.total_latency_ms for t in traces)
    avg_latency = total_latency / len(traces) if traces else 0.0

    all_spans: list[dict[str, Any]] = []
    gate_latencies: list[float] = []
    planner_latencies: list[float] = []
    composer_latencies: list[float] = []

    for t in traces:
        for s in t.spans:
            all_spans.append(asdict(s))
            if "gate" in s.name.lower():
                gate_latencies.append(s.duration_ms)
            elif "plan" in s.name.lower() or "intent" in s.name.lower():
                planner_latencies.append(s.duration_ms)
            elif "compose" in s.name.lower():
                composer_latencies.append(s.duration_ms)

    avg_gate_ms = sum(gate_latencies) / len(gate_latencies) if gate_latencies else 0.0
    avg_planner_ms = sum(planner_latencies) / len(planner_latencies) if planner_latencies else 0.0
    avg_composer_ms = sum(composer_latencies) / len(composer_latencies) if composer_latencies else 0.0

    latest = traces[-1]
    return {
        "deal_id": deal_id,
        "trace_id": latest.trace_id,
        "prompt_version": latest.prompt_version,
        "available": True,
        "turns_count": len(traces),
        "total_cost_usd": round(total_cost_usd, 6),
        "total_cost_inr": round(total_cost_inr, 4),
        "total_tokens": total_tokens,
        "avg_latency_ms": round(avg_latency, 1),
        "planner_ttft_ms": round(avg_planner_ms, 1),
        "composer_latency_ms": round(avg_composer_ms, 1),
        "gate_validation_ms": round(avg_gate_ms, 2),
        "spans": all_spans,
    }


async def _dispatch_to_phoenix(trace: TurnTrace) -> None:
    """Non-blocking OpenTelemetry payload export to Arize Phoenix."""
    phoenix_url = os.environ.get("COUNTER_PHOENIX_URL", "").rstrip("/")
    if not phoenix_url:
        return
    payload = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "counter-negotiation"}},
                        {"key": "deal.id", "value": {"stringValue": trace.deal_id}},
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "counter.graph"},
                        "spans": [
                            {
                                "traceId": trace.trace_id,
                                "name": s.name,
                                "attributes": [
                                    {"key": k, "value": {"stringValue": str(v)}}
                                    for k, v in s.attributes.items()
                                ],
                            }
                            for s in trace.spans
                        ],
                    }
                ],
            }
        ]
    }
    try:
        async with httpx.AsyncClient(timeout=1.0) as client:
            await client.post(phoenix_url, json=payload)
    except Exception:
        # Phoenix service might not be running locally; fail silently
        pass
