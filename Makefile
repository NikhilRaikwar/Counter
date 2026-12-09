# One-command local setup. Two processes after that: `make backend` and `make frontend`.
# Measured results, with no model key: `make eval`.

PY ?= python3
VENV := backend/.venv
BIN := $(VENV)/bin

.PHONY: setup backend frontend eval test up

setup:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -r backend/requirements.lock
	$(BIN)/pip install -e backend --no-deps
	test -f .env || cp .env.example .env
	cd backend && ../$(BIN)/python -m alembic upgrade head
	npm install

backend:
	cd backend && ../$(BIN)/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

frontend:
	npm run dev

test:
	cd backend && ../$(BIN)/python -m pytest tests -q

eval:
	$(BIN)/python evals/run_eval.py --mock
	$(BIN)/python evals/run_eval.py --ablation
	$(BIN)/python evals/run_selfplay.py --seeded --deals 64 --seed 0
	$(BIN)/python evals/run_eval.py --replay
	$(BIN)/python evals/check_replay.py

up:
	docker compose up --build api
