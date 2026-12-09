# Recorded planner cassette

`manifest.json` is the source of truth for the default cassette.

The committed default is `openai/gpt-4o-mini` at prompt `p_4471c85738b50d66`, status `recorded`. Replay takes the model id from `manifest["model"]`. A placeholder id does not match the cassette keys.

Haiku 4.5 and Gemini 3 Flash preview each have a manifest and a jsonl under `live/`. Replay one of those with `--manifest` pointed at that file.

`status` stays `not_recorded` only when this file says so. Record a replacement with:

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
