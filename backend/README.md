# Counter Backend

FastAPI backend for Counter's bounded AI negotiation and payment authorization pipeline.

## Public demo

In Render, open counter-api → Environment and set `DEMO_OFFER_SEED_ENABLED=true`.
Save and deploy after migrations. The startup hook creates or repairs the reusable
Growth Sprint template. Each visit starts a fresh negotiation. A healthy database
alone does not guarantee that this offer exists.

Check `GET /api/public/offers/growth-sprint-demo` for HTTP 200 and
`POST /api/public/offers/growth-sprint-demo/deals` for HTTP 201. Keep the
returned buyer capability private. The two inspector examples use read-only
fixtures and never require merchant credentials.

To check all four links, run `node tests/demo.cjs` from the repository root
with Playwright and Chromium installed. Set `DEMO_URL` to the frontend origin
and configure `VITE_COUNTER_API_URL` to point to the seeded backend.

## Core Modules
- **Policy Extraction:** Structured extraction of commercial limits from plain English merchant rules.
- **LangGraph Negotiation:** Multi-step cognitive loop (Observe → Plan → Gate Check → Replan → Compose).
- **Deterministic Strategy Gate:** Merchant-controlled concession curves and step-size governance.
- **Deterministic Financial Policy Gate:** Immutable floor price, list price, max discount, and round checks.
- **Transactional Agreement Locking:** SQLite/Postgres atomic agreement state machine.
- **Razorpay Payment Links:** Server-side Test Mode payment link creation bound to locked agreements.
- **Signed Webhook Verification:** HMAC-SHA256 signature verification establishing canonical payment truth.

## Reproducible Local Setup

From `backend/` with Python 3.11+:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock
.venv/Scripts/python -m pip install -e . --no-deps
.venv/Scripts/python -m alembic upgrade head
```

Run test suite & API:

```bash
.venv/Scripts/python -m pytest
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

See root [README.md](../README.md) and [/docs](https://counter.nikhilraikwar.me/docs) for full system architecture.
