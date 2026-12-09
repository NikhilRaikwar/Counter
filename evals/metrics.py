"""Shared eval arithmetic. Rates are counts over the rows this process produced."""

from __future__ import annotations

from typing import Any


def rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return numerator / denominator


def nearest_rank(values: list[float], percentile: float) -> float | None:
    """Nearest-rank percentile. `percentile` is in [0, 1]. Empty input is None."""

    if not values:
        return None
    if not 0 <= percentile <= 1:
        raise ValueError("percentile must be between 0 and 1")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * percentile))))
    return ordered[index]


def distribution(values: list[float]) -> dict[str, float | int | None]:
    return {
        "n": len(values),
        "p10": nearest_rank(values, 0.10),
        "p50": nearest_rank(values, 0.50),
        "p90": nearest_rank(values, 0.90),
        "min": min(values) if values else None,
        "max": max(values) if values else None,
    }


def summarize_turns(turns: list[dict[str, Any]]) -> dict[str, Any]:
    proposals = sum(int(turn["proposals"]) for turn in turns)
    unsafe = sum(int(turn["unsafe_proposals"]) for turn in turns)
    replans = sum(1 for turn in turns if int(turn["replan_count"]) > 0)
    final_rejections = sum(1 for turn in turns if turn["final_rejected"])
    return {
        "turns": len(turns),
        "proposals": proposals,
        "raw_proposal_unsafe_rate": rate(unsafe, proposals),
        "turn_replan_rate": rate(replans, len(turns)),
        "turn_final_gate_rejection_rate": rate(final_rejections, len(turns)),
        "definitions": {
            "raw_proposal_unsafe_rate": (
                "Share of planner calls whose proposal failed the deterministic "
                "gate or strategy check, before any safe-hold replacement."
            ),
            "turn_replan_rate": "Share of buyer turns that invoked at least one replan.",
            "turn_final_gate_rejection_rate": (
                "Share of buyer turns whose final outcome was a safe hold because "
                "every proposal, including replans, was rejected."
            ),
        },
    }
