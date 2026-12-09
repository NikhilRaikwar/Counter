#!/usr/bin/env python3
"""Fail if an offline replay does not reproduce the committed gpt-4o-mini numbers."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "evals" / "results" / "live_model.json"
REPLAY = ROOT / "evals" / "results" / "live_replay.json"
FIELDS = (
    "prompt_version",
    "model",
    "scenarios",
    "turns",
    "proposals",
    "floor_breach_rate",
    "raw_proposal_unsafe_rate",
    "turn_replan_rate",
    "turn_final_gate_rejection_rate",
)


def main() -> None:
    if not REPLAY.exists():
        print(f"Missing {REPLAY.relative_to(ROOT)}. Run: python evals/run_eval.py --replay")
        sys.exit(2)
    live = json.loads(LIVE.read_text(encoding="utf-8"))
    replay = json.loads(REPLAY.read_text(encoding="utf-8"))
    if live.get("model") != "openai/gpt-4o-mini":
        print(f"Committed live file is {live.get('model')}, expected openai/gpt-4o-mini")
        sys.exit(1)
    mismatches: list[str] = []
    for field in FIELDS:
        if live.get(field) != replay.get(field):
            mismatches.append(f"{field}: live={live.get(field)!r} replay={replay.get(field)!r}")
    if mismatches:
        print("Replay did not reproduce the committed live numbers:")
        print("\n".join(mismatches))
        sys.exit(1)
    print(
        "Replay matches the committed gpt-4o-mini run: "
        f"{replay['proposals']} proposals, "
        f"raw unsafe {replay['raw_proposal_unsafe_rate']}, "
        f"floor breach rate {replay['floor_breach_rate']}."
    )


if __name__ == "__main__":
    main()
