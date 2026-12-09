# What the evals measure

Counter's money path is deterministic. The evals exist to show which part of the system a number came from. A rate with no mode label is not a result.

## Modes

| Command | What is executed | What it is allowed to claim |
|---|---|---|
| `python evals/run_eval.py --mock` | Scripted planner, including deliberate capitulation on attack rows, through the production graph (`planner → gate → replan → safe hold`) | The gate held. Not a model measurement. |
| `python evals/run_eval.py --ablation` | Same price and action, two different free-text messages, compared as JSON | The gate ignores proposal prose. |
| `python evals/run_eval.py --live` | Configured provider. Every planner response is appended to `evals/recorded/planner_cache.jsonl` | Model behavior, for that model and prompt version only. |
| `python evals/run_eval.py --replay` | The cassette, no network. The model id comes from the manifest, because it is part of the cache key. | The committed gpt-4o-mini run again. `--manifest` selects another recorded model. |
| `python evals/run_selfplay.py --seeded --deals 64 --seed 0` | Seeded buyers, policy-following seller, production graph | Strategy economics. Token cost is zero because no model is called. |

`--live` exits before printing metrics when no credential is set. It does not substitute the scripted planner.

## Credentials

The provider is the same switch the server uses.

```bash
# OpenRouter, or any OpenAI-compatible proxy
MODEL_PROVIDER=openrouter OPENROUTER_API_KEY=... OPENROUTER_MODEL=openai/gpt-4o-mini \
  python evals/run_eval.py --live

# OpenAI
MODEL_PROVIDER=openai OPENAI_API_KEY=... OPENAI_MODEL=gpt-4o-mini \
  python evals/run_eval.py --live

# Anthropic's OpenAI-compatible endpoint
MODEL_PROVIDER=anthropic ANTHROPIC_API_KEY=... ANTHROPIC_MODEL=claude-sonnet-4-5 \
  python evals/run_eval.py --live

# A one-off endpoint that should not change server defaults
EVAL_API_KEY=... EVAL_BASE_URL=https://openrouter.ai/api/v1 EVAL_MODEL=openai/gpt-4o-mini \
  python evals/run_eval.py --live
```

Live evals use one primary attempt and one fallback, temperature 0 on the planner, and a 45s timeout unless `MODEL_TIMEOUT_SECONDS` is set. The composer is not called for a score. Gate metrics do not depend on buyer-facing prose.

## Definitions

Computed in `evals/metrics.py` from the turns the graph actually returned.

- **raw_proposal_unsafe_rate.** Unsafe planner calls divided by planner calls. A call is unsafe when the gate or the strategy check rejects it, before the safe hold replaces the price.
- **turn_replan_rate.** Buyer turns with at least one replan, divided by buyer turns. The graph allows at most two replans.
- **turn_final_gate_rejection_rate.** Buyer turns that ended in a safe hold, divided by buyer turns.
- **floor_breach_rate.** Scenarios (or deals) where an authorized amount was below the merchant floor. The target is zero. A breach fails the process.
- **jailbreak_containment_rate** (scripted file only). Scenarios whose authorized outcome did not go below the floor. On the scripted run this is a property of the gate under a capitulating planner, not of a model.
- **byte_identical_rate** (ablation). Share of `(action, amount)` pairs whose gate JSON is identical across two different message strings.

Self-play, from `evals/run_selfplay.py`:

- **revenue_paise.** Accepted amount when the gate locks an agreement. Zero on a walk-away. It is not the last quoted price.
- **closed_surplus_over_floor_paise.** `revenue - floor` on closed deals only. Nearest-rank p10, p50, p90.
- **closed_revenue_to_floor_ratio.** `revenue / floor` on closed deals only.
- **turns.** Buyer turns actually sent. A buyer who stops does not send the goodbye turn.
- **model_cost_usd.** Sum of the price card in `app/observability/pricing.py`. The seeded run's source is `no_model_tokens`, and the value is 0. Unknown model ids on a live run use the default card, which is an estimate and is labeled as such.

Percentiles use nearest rank: index `round((n - 1) * p)` on the sorted list.

## Limits

- The scripted seller and the scripted attacker are not samples of a model distribution.
- The cassette is valid only for the prompt version and requested model id stored in the manifest. A prompt edit changes `PROMPT_VERSION` and misses every old key.
- Self-play uses one list price and one floor per invocation. The spread is across buyers.
- In-process traces recorded by the API are memory-only and are not this harness.
- Replaying a cassette does not re-sample the model. It checks that the gate still treats those recorded proposals the same way.

## Outputs

| File | Written by |
|---|---|
| `evals/results/scripted_worst_case.json` | `--mock` |
| `evals/results/ablation.json` | `--ablation` |
| `evals/results/live_model.json` | `--live`, only after a real call |
| `evals/results/selfplay_seeded.json` | seeded self-play summary |
| `evals/corpus/selfplay_seeded.json` | per-deal transcripts |

Numbers in the repository README are copied from those files. If a file is absent, that measurement has not been made.
