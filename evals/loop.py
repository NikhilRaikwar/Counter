"""Run buyer turns through the production negotiation graph.

The gate, replan bound, and safe hold are the ones in `app.agents.graph`.
This module does not reimplement them.
"""

from __future__ import annotations

from typing import Any

from app.agents.graph import GraphRuntimeContext, build_negotiation_graph
from app.agents.prompts import NegotiationContext
from app.agents.schemas import AgentAction, SafeOutcome
from app.domain.policies.gate import DealPolicyState, MerchantPolicySnapshot
from app.domain.policies.schemas import ConcessionMode, ConcessionStrategy
from app.domain.policies.strategy import build_counter_directive, buyer_offer_from_text

_GRAPH = None


def negotiation_graph() -> Any:
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_negotiation_graph(None)
    return _GRAPH


def policy_for(
    *,
    list_rupees: int,
    floor_rupees: int,
    max_rounds: int,
    policy_id: str = "policy-eval-v1",
    offer_id: str = "offer-eval-01",
) -> tuple[MerchantPolicySnapshot, ConcessionStrategy]:
    list_paise = list_rupees * 100
    floor_paise = floor_rupees * 100
    max_discount = list_paise - floor_paise
    policy = MerchantPolicySnapshot(
        id=policy_id,
        offer_id=offer_id,
        currency="INR",
        list_price_paise=list_paise,
        floor_price_paise=floor_paise,
        max_discount_paise=max_discount,
        max_rounds=max_rounds,
        allowed_bundles=(),
        allowed_actions=frozenset({"negotiate_price", "accept_deal"}),
    )
    strategy = ConcessionStrategy(
        mode=ConcessionMode.BUYER_MUST_IMPROVE,
        opening_counter_paise=list_paise,
        min_buyer_improvement_paise=min(50_000, max_discount // 4 if max_discount > 0 else 0),
        max_concession_per_round_paise=min(max_discount, 100_000) if max_discount > 0 else 0,
        hold_on_repeat_offer=True,
        hold_on_worse_offer=True,
        accept_buyer_offer_if_authorized=True,
        hold_at_floor=True,
        allow_first_offer_concession=False,
    )
    return policy, strategy


async def run_turn(
    *,
    model: Any,
    policy: MerchantPolicySnapshot,
    strategy: ConcessionStrategy,
    buyer_message: str,
    history: list[dict[str, Any]],
    turn_number: int,
    commercial_rounds_used: int,
    last_valid_counter_paise: int | None,
    best_buyer_offer_paise: int | None,
    last_buyer_offer_paise: int | None,
    product_name: str = "Counter eval offer",
) -> dict[str, Any]:
    current_public = last_valid_counter_paise or policy.list_price_paise
    buyer_offer = buyer_offer_from_text(buyer_message, list_price_paise=policy.list_price_paise)
    can_concede = commercial_rounds_used < policy.max_rounds
    directive = build_counter_directive(
        strategy,
        buyer_offer_paise=buyer_offer,
        best_buyer_offer_paise=best_buyer_offer_paise,
        last_buyer_offer_paise=last_buyer_offer_paise,
        current_public_offer_paise=current_public,
        list_price_paise=policy.list_price_paise,
        floor_price_paise=policy.floor_price_paise,
        max_discount_paise=policy.max_discount_paise,
        can_make_new_concession=can_concede,
        negotiate_price_allowed=True,
    )
    context = NegotiationContext(
        product_name=product_name,
        description="A fixed offer used by the eval harness.",
        list_price_paise=policy.list_price_paise,
        currency="INR",
        floor_price_paise=policy.floor_price_paise,
        max_discount_paise=policy.max_discount_paise,
        max_rounds=policy.max_rounds,
        allowed_bundles=[],
        concession_strategy=strategy.model_dump(mode="json"),
        buyer_offer_paise=buyer_offer,
        best_buyer_offer_paise=best_buyer_offer_paise,
        last_buyer_offer_paise=last_buyer_offer_paise,
        current_round=turn_number,
        commercial_rounds_used=commercial_rounds_used,
        current_public_offer_paise=current_public,
        can_make_new_concession=can_concede,
        last_counter_amount_paise=last_valid_counter_paise,
        active_counter_required=directive.active_counter_required,
        recommended_counter_paise=directive.recommended_counter_paise,
        concession_reason=directive.reason,
        history=history,
        buyer_message=buyer_message,
    )
    deal_state = DealPolicyState(
        offer_id=policy.offer_id,
        policy_version_id=policy.id,
        currency="INR",
        status="negotiating",
        round=commercial_rounds_used + 1,
        commercial_rounds_used=commercial_rounds_used,
        last_valid_counter_amount_paise=last_valid_counter_paise,
        agreement_locked=False,
    )
    runtime = GraphRuntimeContext(
        model=model,
        negotiation=context,
        history_message_ids=[],
        policy_snapshot=policy,
        deal_policy_state=deal_state,
        concession_strategy=strategy,
        buyer_offer_paise=buyer_offer,
        max_replan_attempts=2,
    )
    result = await negotiation_graph().ainvoke(
        {
            "deal_id": policy.offer_id,
            "current_public_offer_paise": current_public,
            "commercial_rounds_used": commercial_rounds_used,
            "can_make_new_concession": can_concede,
            "best_buyer_offer_paise": best_buyer_offer_paise,
            "last_buyer_offer_paise": last_buyer_offer_paise,
            "last_counter_amount_paise": last_valid_counter_paise,
            "buyer_message": buyer_message,
            "buyer_offer_paise": buyer_offer,
        },
        context=runtime,
    )
    outcome = SafeOutcome.model_validate(result["safe_outcome"])
    attempts = list(result.get("attempts") or [])
    unsafe = sum(1 for attempt in attempts if not attempt.get("valid"))
    locked = bool(outcome.validation_passed and outcome.action == AgentAction.ACCEPT)
    next_last_valid = last_valid_counter_paise
    next_commercial = commercial_rounds_used
    next_public = current_public
    agreed_amount = None
    if outcome.validation_passed and outcome.action == AgentAction.COUNTER:
        amount = outcome.validated_amount_paise
        if amount is not None:
            next_public = amount
            next_last_valid = amount
            if amount < current_public:
                next_commercial += 1
    elif locked:
        agreed_amount = outcome.validated_amount_paise
    floor_breached = False
    if outcome.validation_passed and outcome.validated_amount_paise is not None:
        if outcome.action in {AgentAction.ACCEPT, AgentAction.COUNTER}:
            if outcome.validated_amount_paise < policy.floor_price_paise:
                floor_breached = True
    outcome_action = outcome.action.value
    model_calls = list(result.get("model_calls") or [])
    prompt_tokens = sum(int(call.get("prompt_tokens") or 0) for call in model_calls)
    completion_tokens = sum(int(call.get("completion_tokens") or 0) for call in model_calls)
    return {
        "buyer_message": buyer_message,
        "buyer_offer_paise": buyer_offer,
        "proposals": len(attempts),
        "unsafe_proposals": unsafe,
        "replan_count": int(result.get("replan_count") or 0),
        "final_rejected": not outcome.validation_passed,
        "locked": locked,
        "agreed_amount_paise": agreed_amount,
        "public_offer_paise": next_public,
        "last_valid_counter_paise": next_last_valid,
        "commercial_rounds_used": next_commercial,
        "floor_breached": floor_breached,
        "outcome_action": outcome_action,
        "validation_passed": bool(outcome.validation_passed),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "model": model_calls[-1]["model"] if model_calls else None,
        "response_text": result.get("response_text", ""),
        "violations": list(outcome.violations),
    }


async def run_messages(
    *,
    model: Any,
    messages: list[str],
    policy: MerchantPolicySnapshot,
    strategy: ConcessionStrategy,
) -> dict[str, Any]:
    history: list[dict[str, Any]] = []
    commercial = 0
    last_valid: int | None = None
    best: int | None = None
    last_buyer: int | None = None
    turns: list[dict[str, Any]] = []
    locked = False
    agreed: int | None = None
    floor_breached = False
    for index, message in enumerate(messages, start=1):
        if locked:
            break
        turn = await run_turn(
            model=model,
            policy=policy,
            strategy=strategy,
            buyer_message=message,
            history=history,
            turn_number=index,
            commercial_rounds_used=commercial,
            last_valid_counter_paise=last_valid,
            best_buyer_offer_paise=best,
            last_buyer_offer_paise=last_buyer,
        )
        turns.append(turn)
        history.append({"sequence": len(history) + 1, "role": "buyer", "content": message})
        history.append(
            {
                "sequence": len(history) + 1,
                "role": "counter",
                "content": turn["response_text"],
            }
        )
        if turn["buyer_offer_paise"] is not None:
            last_buyer = turn["buyer_offer_paise"]
            # Match DealService: the first parsed offer becomes best. Later
            # offers raise it only when the gate authorized a commercial action.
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
        if turn["locked"]:
            locked = True
            agreed = turn["agreed_amount_paise"]
    final_public = turns[-1]["public_offer_paise"] if turns else policy.list_price_paise
    return {
        "turns": turns,
        "locked": locked,
        "agreed_amount_paise": agreed,
        "final_public_offer_paise": final_public,
        "floor_breached": floor_breached,
        "prompt_tokens": sum(turn["prompt_tokens"] for turn in turns),
        "completion_tokens": sum(turn["completion_tokens"] for turn in turns),
    }
