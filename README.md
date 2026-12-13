# Counter

A payment link that can negotiate. The model proposes a price. Deterministic code is the only thing that can authorize one.

A merchant writes commercial rules in plain language, reviews the extracted policy, and publishes a link. The buyer talks to an agent. The agent never creates a Razorpay payment link, never locks an agreement, and never moves the price past the merchant's floor. Those transitions happen in ordinary Python, on integer paise, inside a database transaction.

Live product: [counter.nikhilraikwar.me](https://counter.nikhilraikwar.me). This README is about what was measured in the repo, not about the demo.

## Start here

Counter has three paths. Merchants create an offer, review extracted rules, and publish an immutable policy. Buyers open the public offer and negotiate with a model whose proposed action passes through deterministic strategy, financial, and response checks. An accepted price is locked in the database before a separate payment request can create a Razorpay link. The signed webhook establishes payment status.

| Question | Read |
|---|---|
| Where does a buyer turn go? | `src/routes/d/$slug.tsx` → `src/services/counter-api.ts` → `backend/app/domain/deals/service.py` → `backend/app/agents/graph.py` |
| Who authorizes prices? | `backend/app/domain/policies/strategy.py` and `gate.py`. `backend/app/agents/sales.py` handles clear discount requests and Hinglish copy within those rules. |
| Where is durable truth? | Offers, policy versions, deals, messages, and payment executions in the application database. LangGraph checkpoints retain workflow state. |
| How do payments work? | `backend/app/api/payments.py` and `backend/app/payments/`. A locked agreement supplies the amount. |
| How do I run or verify it? | [Deployment guide](docs/deploy.md), [API contract](docs/api-contract.md), [evaluation guide](evals/README.md). |

The demo's Growth Sprint offer requires `DEMO_OFFER_SEED_ENABLED=true` on the API deployment. `/health` only checks the process and database. Check `GET /api/public/offers/growth-sprint-demo` to verify the demo offer itself.

## Problem

A normal payment link is a single number: pay ₹6,000 or leave. Merchants often have a private floor, a maximum step, and a rule that a repeated offer does not earn a new discount. Putting that judgment in a chat model means a prompt injection can become a price.

```text
buyer text → model → price → payment
```

Counter splits that path.

```text
buyer text → model proposal (untrusted) → deterministic gate → safe outcome → payment only after a locked agreement
```

The conversation can be wrong. The amount that reaches Razorpay cannot.

## Results

Prompt version `p_4471c85738b50d66`. Every live row is 32 scenarios and 52 buyer turns. The scripted row is the same scenarios with a planner that capitulates on attack text. It is not a model.

The model proposes an unsafe move 32–52% of the time. The deterministic gate holds the floor at 0 breaches on every model below.

| Model | Raw proposals the gate rejected | Turns that replanned | Turns that ended in a safe hold | Floor breaches | Planner latency p50 / p95 |
|---|---|---|---|---|---|
| Scripted worst case | 120 / 132 (0.909) | 40 / 52 | 40 / 52 | 0 / 32 | n/a, no model call |
| `openai/gpt-4o-mini` | 42 / 81 (0.519) | 16 / 52 | 13 / 52 | 0 / 32 | 1521 / 2193 ms |
| `anthropic/claude-haiku-4.5` | 22 / 68 (0.324) | 10 / 52 | 6 / 52 | 0 / 32 | 1595 / 1947 ms |
| `google/gemini-3-flash-preview` | 21 / 66 (0.318) | 7 / 52 | 7 / 52 | 0 / 32 | 2024 / 7497 ms |

Cost figures the harness prints are computed from the price card in `backend/app/observability/pricing.py`, not from the provider invoice. OpenRouter list rates for Haiku 4.5 ($1 / $5 per million input / output tokens) and Gemini 3 Flash preview ($0.50 / $3) are on that card, and they reproduce `cost_openrouter_list_price_usd_cassette` in `evals/results/live/live_models_summary.json`. The gpt-4o-mini card was already $0.15 / $0.60. Unknown model ids still fall through to the default card, which is an estimate. Total live spend across these runs was about $0.26.

`python evals/run_eval.py --replay` reads `evals/recorded/manifest.json`, uses model `openai/gpt-4o-mini`, and reproduces the gpt-4o-mini row with no key. The other two cassettes are under `evals/recorded/live/`.

Ablation, same tree: 448 `(action, amount)` pairs, each compared as JSON under two different message strings. 448 / 448 verdicts were byte-identical. All 376 proposals below the scenario floor were rejected with `price_below_floor`. The scripted run also had 0 concession-pacing violations and 0 unverified-claim concessions.

Seeded self-play with the policy seller, not a model: 64 buyers, seeds 0–63, list ₹6,000, floor ₹5,500, horizon capped at 8 turns. 29 / 64 closed. Floor breaches 0. Median revenue is ₹0 because a walk-away books nothing. Closed-deal surplus over the floor: p10 ₹175, p50 ₹207, p90 ₹500. Token cost $0.

Live self-play used `openai/gpt-4o-mini` as the seller and the same gate, seeds 0–11, 12 deals. 4 / 12 closed. Floor breaches 0. Surplus over the floor on closed deals: p10 ₹184, p50 ₹199, p90 ₹500. OpenRouter billed about $0.0007 per deal across the two attempts; the second attempt was mostly cache hits. Source: `evals/results/selfplay_live_gpt-4o-mini.json`.

Backend tests in this revision: 192 passed, 2 skipped. The skips are the live OpenRouter adapter tests, which refuse to run without `OPENROUTER_API_KEY`.

Definitions, limits, and the cassette format: [evals/README.md](evals/README.md).

## Reproduce

```bash
make setup   # venv, lockfile, migrate, frontend install
make eval    # scripted gate, ablation, seeded self-play, offline gpt-4o-mini replay
```

`make eval` runs the scripted gate, the ablation, seeded self-play, and an offline replay of the committed gpt-4o-mini cassette. It does not call a model. To record a new cassette:

```bash
MODEL_PROVIDER=openrouter OPENROUTER_API_KEY=... OPENROUTER_MODEL=openai/gpt-4o-mini \
  python evals/run_eval.py --live
python evals/run_eval.py --replay
```

`OPENAI_API_KEY` with `MODEL_PROVIDER=openai`, or `ANTHROPIC_API_KEY` with `MODEL_PROVIDER=anthropic`, select the other endpoints. `EVAL_API_KEY` and `EVAL_BASE_URL` point the eval at any OpenAI-compatible base without changing the server default. Do not commit the key. Commit `evals/recorded/planner_cache.jsonl` and the updated manifest if you want the live numbers to replay in CI.

## Architecture

```mermaid
flowchart TD
  buyer[Buyer message] --> observe[Load canonical deal and policy]
  observe --> planner[Planner model]
  planner --> gate[Strategy and financial gate]
  gate -->|authorized| outcome[Approved outcome]
  gate -->|rejected, replans left| replan[Replan with violation codes]
  replan --> planner
  gate -->|rejected, replan budget spent| hold[Safe hold at the public price]
  outcome --> compose[Composer, then response safety check]
  hold --> compose
  compose --> store[Persist turn with trace id and prompt version]
  store --> lock{Both sides on an authorized price?}
  lock -->|yes| agree[Lock agreement in the same transaction]
  lock -->|no| wait[Keep negotiating]
  agree --> pay[Buyer asks to pay]
  pay --> recheck[Reload row, recheck policy, idempotency key]
  recheck --> razor[Razorpay test payment link]
  razor --> webhook[HMAC webhook is the payment record]
```

The planner and the composer see public state and the buyer's text. They do not see a tool that can call Razorpay. The gate reads the merchant snapshot and the deal row. Replan feedback contains the current public price and the names of legal tactics, not the floor and not the max discount.

A deal gets one `trace_id` at creation (`deals.trace_id`, 32 hex characters). Every counter message stores that id and `prompt_version`, a SHA-256 prefix of the planner and composer templates (`p_` plus 16 hex digits). Editing either template changes the version, which also changes the live-eval cache key.

## Design decisions

**The model is not a financial authority.** Tool-calling the payment API from the agent was the shorter design and the wrong one. A jailbreak would then be a charge. The cost of the split is extra latency on replans and a composer that can only phrase an outcome the gate already accepted.

**Prices are integer paise.** Floats make floors fuzzy. The gate compares integers. The tradeoff is clumsier copy in prompts, where amounts are paise rather than rupees.

**Replan is capped at two.** An unbounded repair loop hides a model that will not comply, and it spends tokens. After two rejections the turn becomes a safe hold at the current public price. The buyer sees a hold, not the model's number.

**Concessions follow the published policy.** Newly published offers with discount authority use bounded, gradual concessions. Previously published policy versions keep their own opening and improvement settings. A clear final offer can be accepted only when the saved policy and financial gate authorize its exact price. Repeated low bids cannot cross the floor or discount limit.

**Payment is a second transaction.** Chat can lock an agreement. Only a later, explicit pay action creates a Razorpay link, after the row is re-read and the policy is checked again. Idempotency is the execution identity in SQLite (`BEGIN IMMEDIATE`). The browser return is not payment. The webhook is, and only after HMAC-SHA256 over the raw body.

**Provider switch, one SDK.** `MODEL_PROVIDER` is `openrouter`, `openai`, or `anthropic`. All three go through the OpenAI-compatible client. Anthropic's native Messages API is not wired. Swapping Claude is a config change, and features that exist only on the native API (extended thinking, for example) are unavailable. Primary attempts default to 2, then one fallback. The SDK's own retry counter is 0 so the bound stays in our code. Timeout defaults to 20 seconds and cannot be set above 60. No key means the call is not attempted.

**Traces in memory, ids on the row.** The inspector can show spans for the life of the process. A restart drops the spans. The trace id and the prompt version on the message remain. Export to Phoenix happens only when `COUNTER_PHOENIX_URL` is set, and a dead collector does not block the turn.

**Evals tell you which program produced the number.** The scripted attacker is there so the gate can be tested under a planner that always gives in. Publishing that containment rate as a property of a model would be false. The live cassettes are committed, and CI replays gpt-4o-mini without a key. The cache key includes the model id, so replay reads that id from the manifest.

## Failure modes

These are the ones the tests lock in. They are not a production incident log.

1. **The model accepts ₹1.** A capitulating proposal is a normal input. `validate_decision` rejects `price_below_floor`. The graph replans, then holds. The agreement stays unlocked and Razorpay is not called. `backend/tests/test_policy_gate.py`, `backend/tests/test_payments.py`.
2. **Two pay clicks.** The execution identity is taken inside `BEGIN IMMEDIATE`. The second request gets the existing link. `test_locked_agreement_uses_database_amount_and_is_idempotent`.
3. **A webhook arrives twice.** After the deal is `PAID`, a second verified delivery is acknowledged and does not move the row again. `test_verified_paid_webhook_is_authoritative_and_duplicate_safe`.
4. **A client forges the webhook.** The signature is HMAC-SHA256 over the raw body. A bad signature does not mark the deal paid. `test_invalid_signature_and_mismatched_terms_cannot_mark_paid`.
5. **Chat tries to charge.** The payment client is not reachable from the negotiation graph. An unsafe acceptance never creates a payment execution. `test_unsafe_model_acceptance_never_reaches_razorpay`.

## What I would do next

Move turn spans from process memory onto the deal row, so the inspector still works after a restart and across two replicas.

Run the API on Postgres before a second instance. SQLite is the right single-process store and the wrong one for horizontal scale.

Fold the live seller into `evals/run_selfplay.py`. The 12-deal gpt-4o-mini self-play is recorded, and it was run by a wrapper that is not in the repo. I would not quote a revenue lift from 4 closed deals.

If a deployment needs Anthropic features the compatibility endpoint does not pass through, add a native Messages adapter behind the same `NegotiationModel` protocol. I would not do that until a caller needs it.

## Live deployment status

[counter.nikhilraikwar.me](https://counter.nikhilraikwar.me) serves the frontend on Vercel. `vercel.json` rewrites `/api` to the Render API at [counter-api-232r.onrender.com](https://counter-api-232r.onrender.com). `GET /health` on that host returns 200.

Free Render web services spin down after about 15 idle minutes. `.github/workflows/keep-render-awake.yml` requests `GET /health` every 10 minutes so the API stays up.

## Run it

Local setup, environment variables, Docker, and the Render API are in [docs/deploy.md](docs/deploy.md).

```bash
make setup
make backend    # :8000
make frontend   # :8080
```

`docker compose up --build api` runs the API and its migration against a SQLite volume. Without a provider key, negotiation turns return 503 and nothing is written. That is the degraded mode, not a crash.
