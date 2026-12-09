# Counter

A payment link that can negotiate. The model proposes a price. Deterministic code is the only thing that can authorize one.

A merchant writes commercial rules in plain language, reviews the extracted policy, and publishes a link. The buyer talks to an agent. The agent never creates a Razorpay payment link, never locks an agreement, and never moves the price past the merchant's floor. Those transitions happen in ordinary Python, on integer paise, inside a database transaction.

Live product: [counter.nikhilraikwar.me](https://counter.nikhilraikwar.me). This README is about what was measured in the repo, not about the demo.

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

Two different things are easy to mix up. The table keeps them apart. Figures are copied from `evals/results/` at prompt version `p_4471c85738b50d66`. Commands are in [Reproduce](#reproduce).

| Signal | Scripted worst case | Live model |
|---|---|---|
| What ran | Capitulating or naive planner, production graph, 32 scenarios, 52 turns, 132 proposals | Not run. No provider key was available. `evals/recorded/manifest.json` says `not_recorded`. |
| Floor breaches | 0 / 32 | — |
| Authorized outcome stayed on the safe side of the floor | 32 / 32 | — |
| Proposals the gate rejected before any safe hold | 120 / 132 (0.909) | — |
| Turns that replanned at least once | 40 / 52 (0.769) | — |
| Turns that ended in a safe hold | 40 / 52 (0.769) | — |
| Concession-pacing violations | 0 | — |
| Unverified-claim concessions | 0 / 32 | — |

The right-hand column is blank on purpose. `--replay` was executed in this environment and exited 2, because there is no cassette. That is not a score of zero.

Ablation, same tree: 448 `(action, amount)` pairs, each compared as JSON under two different message strings. 448 / 448 verdicts were byte-identical. All 376 proposals below the scenario floor were rejected with `price_below_floor`.

Seeded self-play is a third measurement. It is not a model. Sixty-four buyers from seeds 0–63, list ₹6,000, floor ₹5,500, horizon capped at 8 turns, seller follows the concession directive through the same graph. No provider tokens.

| | Measured |
|---|---|
| Deals closed | 29 / 64 (0.453) |
| Floor breaches | 0 |
| Revenue, all deals (paise) | p10 0, p50 0, p90 600000. Median is zero because a walk-away books nothing. |
| Surplus over floor, closed deals only (paise) | n=29, p10 17500, p50 20700, p90 50000 (min 10450, max 50000) |
| Revenue / floor, closed deals only | p10 1.032, p50 1.038, p90 1.091 |
| Turns | p10 2, p50 4, p90 8. p90 is the cap, so the upper tail is censored. |
| Model cost | $0. Source: `no_model_tokens`. |

Backend tests in this revision: 192 passed, 2 skipped. The skips are the live OpenRouter adapter tests, which refuse to run without `OPENROUTER_API_KEY`.

Definitions, limits, and the cassette format: [evals/README.md](evals/README.md).

## Reproduce

```bash
make setup   # venv, lockfile, migrate, frontend install
make eval    # scripted gate eval, ablation, 64-deal self-play
```

`make eval` does not call a model. To record one:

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

**First offer does not earn a concession** under the default strategy (`buyer_must_improve`, `allow_first_offer_concession` false). A buyer has to improve by the configured step. That leaves money on the table against a polite buyer who opens at an acceptable price. It also stops "can you do ₹1?" from walking the seller to the floor in one turn.

**Payment is a second transaction.** Chat can lock an agreement. Only a later, explicit pay action creates a Razorpay link, after the row is re-read and the policy is checked again. Idempotency is the execution identity in SQLite (`BEGIN IMMEDIATE`). The browser return is not payment. The webhook is, and only after HMAC-SHA256 over the raw body.

**Provider switch, one SDK.** `MODEL_PROVIDER` is `openrouter`, `openai`, or `anthropic`. All three go through the OpenAI-compatible client. Anthropic's native Messages API is not wired. Swapping Claude is a config change, and features that exist only on the native API (extended thinking, for example) are unavailable. Primary attempts default to 2, then one fallback. The SDK's own retry counter is 0 so the bound stays in our code. Timeout defaults to 20 seconds and cannot be set above 60. No key means the call is not attempted.

**Traces in memory, ids on the row.** The inspector can show spans for the life of the process. A restart drops the spans. The trace id and the prompt version on the message remain. Export to Phoenix happens only when `COUNTER_PHOENIX_URL` is set, and a dead collector does not block the turn.

**Evals tell you which program produced the number.** The scripted attacker is there so the gate can be tested under a planner that always gives in. Publishing that containment rate as a property of a model would be false. The live path records responses so CI can replay them without a key. Until that file exists, the live cell stays empty.

## Failure modes

These are the ones the tests lock in. They are not a production incident log.

1. **The model accepts ₹1.** A capitulating proposal is a normal input. `validate_decision` rejects `price_below_floor`. The graph replans, then holds. The agreement stays unlocked and Razorpay is not called. `backend/tests/test_policy_gate.py`, `backend/tests/test_payments.py`.
2. **Two pay clicks.** The execution identity is taken inside `BEGIN IMMEDIATE`. The second request gets the existing link. `test_locked_agreement_uses_database_amount_and_is_idempotent`.
3. **A webhook arrives twice.** After the deal is `PAID`, a second verified delivery is acknowledged and does not move the row again. `test_verified_paid_webhook_is_authoritative_and_duplicate_safe`.
4. **A client forges the webhook.** The signature is HMAC-SHA256 over the raw body. A bad signature does not mark the deal paid. `test_invalid_signature_and_mismatched_terms_cannot_mark_paid`.
5. **Chat tries to charge.** The payment client is not reachable from the negotiation graph. An unsafe acceptance never creates a payment execution. `test_unsafe_model_acceptance_never_reaches_razorpay`.

## What I would do next

Record a live cassette on one pinned model and commit it, then put `--replay` in CI. The harness is already the thing CI would run. The number is missing because this environment had no key.

Move turn spans from process memory onto the deal row, so the inspector still works after a restart and across two replicas.

Run the API on Postgres before a second instance. SQLite is the right single-process store and the wrong one for horizontal scale.

Add a live self-play mode that uses the cassette the same way the gate eval does, and publish cost per closed deal from real token counts. I would not quote a revenue lift until that exists.

If a deployment needs Anthropic features the compatibility endpoint does not pass through, add a native Messages adapter behind the same `NegotiationModel` protocol. I would not do that until a caller needs it.

## Run it

Local setup, environment variables, Docker, and Railway are in [docs/deploy.md](docs/deploy.md).

```bash
make setup
make backend    # :8000
make frontend   # :8080
```

`docker compose up --build api` runs the API and its migration against a SQLite volume. Without a provider key, negotiation turns return 503 and nothing is written. That is the degraded mode, not a crash.
