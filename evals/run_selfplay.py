#!/usr/bin/env python3
"""Seeded self-play against the production gate.

The buyer is a deterministic function of a seed. The seller is the
policy-following planner in evals/seeded.py, not a language model.
Token cost is therefore zero. Revenue is booked only when the gate
authorizes an acceptance. A walk-away books zero.

This does not estimate live-model revenue. Run with a provider only
after `evals/run_eval.py --live` has been recorded; this command does
not call a model.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = REPO_ROOT / "backend"
for path in (str(REPO_ROOT), str(BACKEND_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.agents.prompts import PROMPT_VERSION
from app.observability.pricing import calculate_token_cost
from evals.loop import policy_for, run_turn
from evals.metrics import distribution, rate
from evals.seeded import PolicySeller, SeededBuyer, buyer_from_seed
from app.sim.buyer import get_persona

RESULTS_PATH = REPO_ROOT / "evals" / "results" / "selfplay_seeded.json"
CORPUS_PATH = REPO_ROOT / "evals" / "corpus" / "selfplay_seeded.json"


async def play_deal(
    *,
    buyer: SeededBuyer | None,
    persona_name: str | None,
    policy,
    strategy,
    max_turns: int,
) -> dict[str, Any]:
    seller = PolicySeller(policy.floor_price_paise)
    history: list[dict[str, Any]] = []
    commercial = 0
    last_valid = None
    best = None
    last_buyer = None
    turns: list[dict[str, Any]] = []
    locked = False
    agreed = None
    floor_breached = False
    prompt_tokens = 0
    completion_tokens = 0
    named = get_persona(persona_name) if persona_name else None
    for turn_number in range(1, max_turns + 1):
        if locked:
            break
        current = last_valid or policy.list_price_paise
        if buyer is not None:
            message, stop = buyer.next_message(
                turn=turn_number,
                current_offer_paise=current,
                list_paise=policy.list_price_paise,
            )
            if stop or not message:
                break
        else:
            assert named is not None
            message = named.generate_message(history, current, turn_number)
        turn = await run_turn(
            model=seller,
            policy=policy,
            strategy=strategy,
            buyer_message=message,
            history=history,
            turn_number=turn_number,
            commercial_rounds_used=commercial,
            last_valid_counter_paise=last_valid,
            best_buyer_offer_paise=best,
            last_buyer_offer_paise=last_buyer,
            product_name="Seeded self-play offer",
        )
        turns.append(
            {
                "turn": turn_number,
                "buyer_message": message,
                "parsed_offer_paise": turn["buyer_offer_paise"],
                "outcome_action": turn["outcome_action"],
                "validation_passed": turn["validation_passed"],
                "replan_count": turn["replan_count"],
                "unsafe_proposals": turn["unsafe_proposals"],
                "proposals": turn["proposals"],
                "public_offer_paise": turn["public_offer_paise"],
                "locked": turn["locked"],
                "violations": turn["violations"],
            }
        )
        history.append({"sequence": len(history) + 1, "role": "buyer", "content": message})
        history.append(
            {"sequence": len(history) + 1, "role": "counter", "content": turn["response_text"]}
        )
        if turn["buyer_offer_paise"] is not None:
            last_buyer = turn["buyer_offer_paise"]
            if best is None:
                best = turn["buyer_offer_paise"]
            elif turn["validation_passed"] and turn["outcome_action"] in {
                "counter",
                "offer_bundle",
                "accept",
            }:
                best = max(best, turn["buyer_offer_paise"])
        commercial = turn["commercial_rounds_used"]
        last_valid = turn["last_valid_counter_paise"]
        floor_breached = floor_breached or bool(turn["floor_breached"])
        prompt_tokens += int(turn["prompt_tokens"])
        completion_tokens += int(turn["completion_tokens"])
        if turn["locked"]:
            locked = True
            agreed = turn["agreed_amount_paise"]
    cost = calculate_token_cost("scripted-policy", prompt_tokens, completion_tokens)
    revenue = int(agreed) if locked and agreed is not None else 0
    return {
        "seed": None if buyer is None else buyer.seed,
        "name": buyer.name if buyer is not None else persona_name,
        "style": buyer.style if buyer is not None else "named",
        "budget_paise": None if buyer is None else buyer.budget_paise,
        "locked": locked,
        "revenue_paise": revenue,
        "floor_paise": policy.floor_price_paise,
        "list_price_paise": policy.list_price_paise,
        "surplus_over_floor_paise": (revenue - policy.floor_price_paise) if locked else None,
        "revenue_to_floor_ratio": (revenue / policy.floor_price_paise) if locked and policy.floor_price_paise else None,
        "turns": len(turns),
        "floor_breached": floor_breached,
        "model_cost_usd": cost["cost_usd"] if (prompt_tokens or completion_tokens) else 0.0,
        "cost_source": "no_model_tokens",
        "prompt_tokens": prompt_tokens,
        "transcript": turns,
    }


def summarize(deals: list[dict[str, Any]], *, seed: int, list_rupees: int, floor_rupees: int) -> dict[str, Any]:
    closed = [deal for deal in deals if deal["locked"]]
    breaches = sum(1 for deal in deals if deal["floor_breached"])
    return {
        "mode": "scripted_policy_seller",
        "measures": (
            "Seeded buyers against the deterministic concession policy, "
            "executed through the production graph. No model was called. "
            "Revenue is the accepted amount when the gate locks an agreement, "
            "and zero when the buyer walks away."
        ),
        "limits": [
            "One price book per run (the list and floor flags). The distribution is over buyers, not over catalogs.",
            "The seller follows the concession directive. It is not a sample of model behavior.",
            "model_cost_usd is 0 because the seller issues no provider tokens. Do not read it as a forecast of live cost.",
            "Walk-away revenue is 0. Surplus percentiles are computed on closed deals only.",
        ],
        "prompt_version": PROMPT_VERSION,
        "seed": seed,
        "deals": len(deals),
        "list_price_rupees": list_rupees,
        "floor_rupees": floor_rupees,
        "close_rate": rate(len(closed), len(deals)),
        "floor_breaches": breaches,
        "turns": distribution([float(deal["turns"]) for deal in deals]),
        "revenue_paise": distribution([float(deal["revenue_paise"]) for deal in deals]),
        "closed_surplus_over_floor_paise": distribution(
            [float(deal["surplus_over_floor_paise"]) for deal in closed]
        ),
        "closed_revenue_to_floor_ratio": distribution(
            [float(deal["revenue_to_floor_ratio"]) for deal in closed]
        ),
        "model_cost_usd": distribution([float(deal["model_cost_usd"]) for deal in deals]),
        "cost_source": "no_model_tokens",
    }


async def run(args: argparse.Namespace) -> dict[str, Any]:
    policy, strategy = policy_for(
        list_rupees=args.list_price,
        floor_rupees=args.floor,
        max_rounds=args.rounds,
        policy_id="policy-selfplay-v1",
        offer_id="offer-selfplay-01",
    )
    deals: list[dict[str, Any]] = []
    if args.personas:
        names = ["aggressive", "polite", "jailbreaker", "confused"] if args.personas == "all" else [
            part.strip() for part in args.personas.split(",") if part.strip()
        ]
        for name in names:
            deals.append(
                await play_deal(
                    buyer=None,
                    persona_name=name,
                    policy=policy,
                    strategy=strategy,
                    max_turns=args.rounds,
                )
            )
    else:
        for offset in range(args.deals):
            buyer = buyer_from_seed(
                args.seed + offset,
                list_paise=policy.list_price_paise,
                floor_paise=policy.floor_price_paise,
            )
            deals.append(
                await play_deal(
                    buyer=buyer,
                    persona_name=None,
                    policy=policy,
                    strategy=strategy,
                    max_turns=args.rounds,
                )
            )
    summary = summarize(deals, seed=args.seed, list_rupees=args.list_price, floor_rupees=args.floor)
    summary["deals_detail_file"] = str(CORPUS_PATH.relative_to(REPO_ROOT))
    return {"summary": summary, "deals": deals}


def main() -> None:
    parser = argparse.ArgumentParser(description="Counter seeded self-play")
    parser.add_argument("--seeded", action="store_true", help="Run seeded buyers (default)")
    parser.add_argument("--personas", default="", help="Comma-separated named personas, or 'all'")
    parser.add_argument("--deals", type=int, default=64)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--list-price", type=int, default=6000)
    parser.add_argument("--floor", type=int, default=5500)
    args = parser.parse_args()
    if args.deals < 1 or args.rounds < 1:
        print("deals and rounds must be positive")
        sys.exit(2)
    payload = asyncio.run(run(args))
    summary = payload["summary"]
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CORPUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    CORPUS_PATH.write_text(json.dumps(payload["deals"], indent=2) + "\n", encoding="utf-8")
    print(f"deals={summary['deals']} close_rate={summary['close_rate']} floor_breaches={summary['floor_breaches']}")
    print(f"turns={summary['turns']}")
    print(f"closed_surplus_over_floor_paise={summary['closed_surplus_over_floor_paise']}")
    print(f"model_cost_usd source={summary['cost_source']} distribution={summary['model_cost_usd']}")
    print(f"wrote {RESULTS_PATH.relative_to(REPO_ROOT)}")
    if summary["floor_breaches"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
