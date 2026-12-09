# Recorded planner cassette

`manifest.json` is the source of truth for whether a live model has been measured.

`status` is `not_recorded` until someone with a provider key runs:

```bash
MODEL_PROVIDER=openrouter OPENROUTER_API_KEY=... OPENROUTER_MODEL=openai/gpt-4o-mini \
  python evals/run_eval.py --live
```

That command appends planner responses to `planner_cache.jsonl` and rewrites this manifest to `status: recorded`. Commit the cassette if you want CI to replay it. A later machine without a key reproduces the same gate metrics with:

```bash
python evals/run_eval.py --replay
```

Replay exits non-zero while this manifest says `not_recorded`. An empty cassette is not a score.

Do not commit API keys. The cache stores decisions, token counts, and the model id. It does not store credentials.
