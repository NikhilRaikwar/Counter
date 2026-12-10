# Deploying Counter

Counter is a FastAPI service and a Vite frontend. The model is optional at boot. With no provider key the API still serves health, offers, and the deterministic gate tests; a live negotiation turn returns 503 and writes nothing. Razorpay stays unconfigured until test keys are present, and no payment link is created.

## Local, one command

Requires Python 3.12+ and Node 20+ (the repo uses Bun's lockfile, and `npm install` works).

```bash
make setup
```

That creates `backend/.venv`, installs the lockfile, copies `.env.example` to `.env` when `.env` is missing, runs migrations, and installs the frontend.

Then, in two terminals:

```bash
make backend    # http://127.0.0.1:8000
make frontend   # http://localhost:8080  (proxies /api to the backend)
```

Measured checks, no key required:

```bash
make eval
```

## Docker

The Compose file runs the API and a SQLite volume. Phoenix is behind a profile because the server does not export traces unless `COUNTER_PHOENIX_URL` is set. Redis is not part of the stack; the app does not use it.

```bash
cp .env.example .env
docker compose up --build api
```

Optional collector:

```bash
docker compose --profile observability up phoenix
```

Set `COUNTER_PHOENIX_URL=http://phoenix:6006/v1/traces` on the API only when that container is on the same network and you want export. A refused connection is not allowed to block a turn: export is skipped when the variable is unset.

The image runs `alembic upgrade head` before uvicorn. `GET /health` checks the database.

## Configuration

Typed settings live in `backend/app/config.py`. Empty secrets stay empty. The provider switch:

| `MODEL_PROVIDER` | Key | Default model env |
|---|---|---|
| `openrouter` (default) | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` |
| `openai` | `OPENAI_API_KEY` | `OPENAI_MODEL` |
| `anthropic` | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` |

Anthropic is called through `https://api.anthropic.com/v1` with the OpenAI-compatible adapter and an `anthropic-version` header. That swaps the model without a second SDK. It does not expose native Messages features such as extended thinking.

Retries are bounded: `MODEL_PRIMARY_ATTEMPTS` (1–3, default 2) on the primary model, then one call to the fallback model. The HTTP client uses `max_retries=0` so the SDK does not add its own loop. Timeout is `MODEL_TIMEOUT_SECONDS`, or `OPENROUTER_TIMEOUT_SECONDS` (default 20, max 60). A missing key fails immediately, without waiting for the timeout. When every attempt fails, the buyer turn is not stored and the API returns 503 `negotiation_unavailable`. If the composer fails after the gate has already approved an outcome, the graph substitutes the deterministic fallback sentence.

Logs are text or JSON (`LOG_FORMAT`). JSON lines include `trace_id` and `prompt_version` on deal events. They do not include buyer text or secrets.

## Render and the frontend

The live API is the Render web service at `https://counter-api-232r.onrender.com`. `GET /health` checks the process and the database. The frontend's `vercel.json` rewrites `/api` to `https://counter-api-232r.onrender.com/api`. `VITE_COUNTER_API_URL` overrides that for local builds. Point `FRONTEND_URL` at the deployed origin so CORS allows it.

A free Render web service spins down after about 15 minutes without traffic. `.github/workflows/keep-render-awake.yml` requests `GET /health` every 10 minutes so the service stays up. The same workflow can be started from the Actions tab.

`backend/railway.toml` is Railway service config. It builds `backend/Dockerfile`, migrates, and checks `/health`. Set the same environment variables as `.env.example` on the service. Use Postgres by setting `DATABASE_URL` to a `postgresql+asyncpg://` URL when you outgrow the single-file SQLite volume. The schema migrations are the ones in `backend/migrations`.

## What is deliberately not production-multi-node

- Deal traces shown in the inspector are in memory. A restart drops them. The trace id on the deal row and on each message survives, because those are in SQLite.
- SQLite plus `BEGIN IMMEDIATE` is the concurrency story for one process. More than one API replica needs Postgres.
- The LangGraph checkpoint file sits next to the database. Keep it on the same volume.
- Razorpay in this repo is test-mode shaped. Webhook truth is HMAC over the raw body. Do not treat the browser return as payment.
