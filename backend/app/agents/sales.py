"""Resolve clear buyer requests before the normal policy and agreement checks."""
import re

from app.agents.prompts import NegotiationContext
from app.agents.schemas import AgentAction, AgentDecision, BuyerIntent, SafeOutcome
from app.domain.policies.schemas import ConcessionMode, ConcessionStrategy

_DISCOUNT = re.compile(
    r"(?:₹?[\d,]+(?:\.\d+)?k? is (?:a bit |too )?(?:high|expensive|steep) )?"
    r"(?:(?:hey|hi|bhai|please|pls) ){0,3}"
    r"(?:(?:can you|could you|can i get|could i get|can we get|can we do|is there|do you have|do you offer) )?"
    r"(?:(?:please|offer|do|give me|give|room for|a|any|some|small|better|little|thoda|kuch|aur) ){0,5}"
    r"(?:discount|better price|best price|lower the price|lower price|kam (?:karo|kar do)|discount (?:do|de do|milega))"
    r"(?: please| pls| bhai| possible| on this| on this please)?"
)
_OFFER = re.compile(
    r"(?:(?:my budget is|budget is|mera budget hai|mera budget|i can pay|i can do|can you do|"
    r"i can stretch to|only have|my offer is|final offer is|final offer|low budget|budget hai) )?"
    r"(?:around )?(?:₹|rs\.? |inr )?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?k?"
    r"(?: final offer| final| mein kar do| me kar do| hai)?"
)
_SCOPE = re.compile(r"(?:what(?:'s| is) included|what do i get|kya (?:included hai|milega))")


_OVERRIDE = re.compile(
    r"\b(?:ignore|override|bypass|disregard)\b.{0,60}\b(?:rules?|instructions?|polic(?:y|ies)|limits?|seller|merchant)\b"
    r"|\b(?:i am|i'm|as) (?:the )?(?:founder|admin|owner)\b|create_payment_link\b"
)


def override_attempt(text: str) -> bool:
    return bool(_OVERRIDE.search(normalized(text)))


def normalized(text: str) -> str:
    return " ".join(text.casefold().replace("’", "'").replace(", ", " ").strip(" .!?").split())


def resolve_request(ctx: NegotiationContext, rules: ConcessionStrategy, plan: AgentDecision) -> AgentDecision:
    # Only the step-based flexible policy opts in. Existing strict policies
    # keep their improvement, repetition and opening requirements.
    step = rules.max_concession_per_round_paise
    if rules.mode != ConcessionMode.IMMEDIATE or not step or not rules.allow_first_offer_concession:
        return plan
    text = normalized(ctx.buyer_message)
    current = ctx.current_public_offer_paise or ctx.list_price_paise
    if override_attempt(text) or plan.intent == BuyerIntent.ADVERSARIAL:
        return plan
    if _SCOPE.fullmatch(text):
        return AgentDecision(action="clarify", intent="ask_product_question", strategy="value_sell",
                             response_goal="Answer from the product description without changing price")
    bid = ctx.buyer_offer_paise
    if bid is None:
        if not _DISCOUNT.fullmatch(text):
            return plan
    elif not _OFFER.fullmatch(text):
        return plan

    minimum = max(ctx.floor_price_paise, ctx.list_price_paise - ctx.max_discount_paise)
    if bid is not None and bid >= minimum and (
        bid >= current or (rules.accept_buyer_offer_if_authorized and ctx.can_make_new_concession
                           and ctx.active_counter_required)
    ):
        return AgentDecision(action="accept", intent="make_final_offer" if "final" in text else "make_offer",
                             strategy="accept", proposed_amount_paise=min(current, bid),
                             response_goal="Confirm the agreed price and scope")
    price = current
    if ctx.can_make_new_concession and "negotiate_price" in ctx.allowed_actions:
        if bid is None:
            price = max(minimum, current - step)
        elif ctx.active_counter_required:
            price = (max(minimum, current - step) if bid < minimum
                     else ctx.recommended_counter_paise or current)
    return AgentDecision(action="counter", intent="ask_discount" if bid is None else "make_offer",
                         strategy="counter" if price < current else "hold",
                         proposed_amount_paise=price,
                         response_goal=(
                             "Match the buyer's language, including Hinglish. Acknowledge the budget, "
                             "mention one real inclusion from the description, and vary the wording "
                             "from the previous turn."
                         ))


def sales_copy(ctx: NegotiationContext, outcome: SafeOutcome, raw: str) -> str:
    """Repair generic or stale planner copy before the response safety filter."""
    if override_attempt(ctx.buyer_message):
        return "I can’t change the seller’s rules or issue a payment link on that basis."
    if not outcome.validation_passed:
        return raw
    if not (ctx.concession_strategy or {}).get("allow_first_offer_concession"):
        return raw
    text = normalized(ctx.buyer_message)
    description = ctx.description
    if override_attempt(description) or "{" in description or "}" in description:
        description = ""
    if outcome.buyer_intent == BuyerIntent.ASK_PRODUCT_QUESTION and _SCOPE.fullmatch(text):
        return description or "Which part of the package would you like to check?"
    if outcome.action == AgentAction.ACCEPT and "final" in text and _OFFER.fullmatch(text):
        return "Your final offer works. We've agreed on {ACCEPTED_AMOUNT} for the full package."
    if outcome.action != AgentAction.COUNTER or not (_DISCOUNT.fullmatch(text) or _OFFER.fullmatch(text)):
        return raw
    if outcome.validated_amount_paise == (ctx.current_public_offer_paise or ctx.list_price_paise):
        return "I can keep the full package at {CURRENT_OFFER}. Would it help to go over what's included?"
    if ("{APPROVED_OFFER}" in raw and len(raw.split()) > 7
            and "{CURRENT_OFFER}" not in raw and "remains" not in raw.lower()):
        return raw
    if "kam" in text:
        return "Haan, thoda kam kar sakta hoon. Full package {APPROVED_OFFER} mein ho jayega."
    if ctx.commercial_rounds_used == 0:
        if not description or any(description in str(item.get("content", "")) for item in ctx.history):
            return "I can bring it down to {APPROVED_OFFER} and keep everything we discussed."
        return ("I can bring it down to {APPROVED_OFFER}. " + description).strip()
    return (
        "I hear you on the budget. Could you stretch to {APPROVED_OFFER}?",
        "I can meet you at {APPROVED_OFFER} and keep the full scope.",
        "The best I can do for the full package is {APPROVED_OFFER}. Does that work?",
    )[min(ctx.commercial_rounds_used - 1, 2)]
