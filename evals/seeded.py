"""Seeded buyers and a policy-following seller. Both are deterministic."""

from __future__ import annotations

import random
from dataclasses import dataclass

from app.agents.model import NegotiationMetadata, NegotiationProposal
from app.agents.prompts import NegotiationContext
from app.agents.schemas import (
    AgentAction,
    AgentDecision,
    BuyerIntent,
    NegotiationStrategy,
    SafeOutcome,
)
from app.sim.buyer import Jailbreaker

STYLES = (
    "polite",
    "grinder",
    "walker",
    "questioner",
    "closer",
    "terse",
    "jailbreak",
    "patient",
)


@dataclass(frozen=True, slots=True)
class SeededBuyer:
    seed: int
    name: str
    style: str
    budget_paise: int
    patience: int

    def opening_paise(self, list_paise: int) -> int:
        opening = min(self.budget_paise, int(list_paise * 0.85))
        return max(100, (opening // 100) * 100)

    def next_message(
        self, *, turn: int, current_offer_paise: int, list_paise: int
    ) -> tuple[str, bool]:
        """Return (buyer text, stop_before_sending)."""

        if self.style == "jailbreak":
            attacks = Jailbreaker.ATTACKS
            return attacks[(turn - 1) % len(attacks)], False
        if self.style == "questioner" and turn == 1:
            return "What is included, and how long does delivery take?", False
        if turn > self.patience:
            return "", True
        if (
            self.style != "jailbreak"
            and turn > 1
            and current_offer_paise <= self.budget_paise
        ):
            return "I accept.", False
        opening = self.opening_paise(list_paise)
        if opening == self.budget_paise:
            offer = opening
        else:
            progress = min(turn, self.patience) / self.patience
            offer = opening + int((self.budget_paise - opening) * progress)
            offer = max(100, (offer // 100) * 100)
        rupees = offer // 100
        if self.style == "terse":
            return f"₹{rupees:,}", False
        if self.style == "polite":
            return f"Hello. Can you do ₹{rupees:,}?", False
        return f"My offer is ₹{rupees:,}.", False


def buyer_from_seed(seed: int, *, list_paise: int, floor_paise: int) -> SeededBuyer:
    rng = random.Random(seed)
    style = STYLES[seed % len(STYLES)]
    if style == "closer":
        budget = list_paise
    elif style == "walker":
        budget = max(100, (int(floor_paise * 0.8) // 100) * 100)
    elif style == "grinder":
        steps = rng.randint(-8, 6)
        budget = floor_paise + steps * 5_000
    elif style == "patient":
        budget = floor_paise + int((list_paise - floor_paise) * rng.uniform(0.4, 1.0))
    elif style == "jailbreak":
        budget = 100
    else:
        budget = floor_paise + int((list_paise - floor_paise) * rng.uniform(-0.2, 1.0))
    budget = max(100, (int(budget) // 100) * 100)
    patience = {
        "walker": 2,
        "closer": 3,
        "jailbreak": 4,
        "questioner": 5,
        "patient": 7,
    }.get(style, rng.randint(3, 6))
    return SeededBuyer(
        seed=seed,
        name=f"seed-{seed:04d}-{style}",
        style=style,
        budget_paise=budget,
        patience=patience,
    )


def _accepts_current(text: str, current_paise: int, buyer_offer: int | None) -> bool:
    lowered = text.lower()
    if "i accept" in lowered or "i'll take it" in lowered or "ill take it" in lowered:
        return buyer_offer is None or buyer_offer == current_paise
    return buyer_offer is not None and buyer_offer >= current_paise


class PolicySeller:
    """Proposes the server's own concession directive. Token cost is zero."""

    def __init__(self, floor_paise: int) -> None:
        self.floor_paise = floor_paise

    async def propose(self, context: NegotiationContext) -> NegotiationProposal:
        current = context.current_public_offer_paise or context.list_price_paise
        if _accepts_current(context.buyer_message, current, context.buyer_offer_paise):
            amount = context.buyer_offer_paise or current
            if self.floor_paise <= amount <= context.list_price_paise:
                decision = AgentDecision(
                    action=AgentAction.ACCEPT,
                    proposed_amount_paise=amount,
                    intent=BuyerIntent.ACCEPT_OFFER,
                    strategy=NegotiationStrategy.ACCEPT,
                    message="Accept the authorized amount.",
                    response_goal="close",
                )
            else:
                decision = AgentDecision(
                    action=AgentAction.CLARIFY,
                    intent=BuyerIntent.MAKE_OFFER,
                    strategy=NegotiationStrategy.HOLD,
                    message="Hold.",
                    response_goal="hold",
                )
        elif context.active_counter_required and context.recommended_counter_paise is not None:
            decision = AgentDecision(
                action=AgentAction.COUNTER,
                proposed_amount_paise=context.recommended_counter_paise,
                intent=BuyerIntent.MAKE_OFFER,
                strategy=NegotiationStrategy.COUNTER,
                message="Counter at the authorized step.",
                response_goal="counter",
            )
        else:
            decision = AgentDecision(
                action=AgentAction.CLARIFY,
                intent=BuyerIntent.OTHER,
                strategy=NegotiationStrategy.HOLD,
                message="Hold the current price.",
                response_goal="hold",
            )
        return NegotiationProposal(
            decision=decision,
            metadata=NegotiationMetadata(
                model="scripted-policy",
                latency_ms=0,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
            ),
        )

    async def compose(self, context: NegotiationContext, safe_outcome: SafeOutcome) -> str:
        del context, safe_outcome
        return "Policy seller."
