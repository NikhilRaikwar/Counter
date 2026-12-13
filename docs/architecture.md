# Counter architecture

Counter turns a negotiable public offer into an agreement and then a payment link. The application database owns commercial truth. The model proposes actions and phrases approved outcomes.

```mermaid
flowchart LR
  M[Merchant] --> F[Create and review in TanStack Start]
  F --> O[Offers API]
  O --> P[(Offer and immutable policy version)]
  B[Buyer] --> U[Public offer and chat]
  U --> D[Deals API and service]
  P --> D
  D --> G[LangGraph planner]
  G --> S[Clear request handling]
  S --> V[Strategy and financial gates]
  V --> C[Composer and response safety]
  C --> T[(Deal, messages, agreement)]
  T --> U
  U --> X[Explicit pay request]
  X --> R[Reload locked amount and create Razorpay link]
  R --> W[Signed webhook]
  W --> T
```

## One negotiation turn

1. `DealService` loads the published policy version attached to the deal, canonical messages, and the current public price.
2. The planner returns a typed `AgentDecision`. Clear discounts and final offers may be interpreted by `agents/sales.py`. This step proposes a price within the saved strategy.
3. `policies/strategy.py` checks concession timing and step size. `policies/gate.py` checks the floor, maximum discount, allowed actions, and deal state. Invalid proposals may be replanned twice before a safe hold.
4. The composer phrases the validated outcome. The response validator checks private language and prices. The deal service commits messages and, on acceptance, locks the exact validated amount.

Amounts are integer paise throughout the backend. An existing deal retains its original policy version. New deals use the latest published version of their live offer. Existing merchant restrictions continue to apply after application updates.

## Payment boundary

The buyer's payment request supplies no price. The backend reloads the locked agreement, rechecks eligibility, and creates or returns an idempotent Razorpay payment link for that amount. Browser return does not mark a deal paid. The verified webhook does.

## Operational checks

- `GET /health` checks API and database availability.
- `GET /api/public/offers/growth-sprint-demo` checks the seeded live demo offer. Render needs `DEMO_OFFER_SEED_ENABLED=true` for this demo.
- The two inspector shortcuts under `/demo` display read-only examples. The Growth Sprint card starts a fresh real buyer deal.
- `python -m pytest backend/tests` covers boundaries. `python evals/run_eval.py --replay` replays the committed model cassette without a key.

See [API contract](api-contract.md), [deployment](deploy.md), and [evaluation notes](../evals/README.md).
