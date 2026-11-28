.PHONY: help install dev api console migrate seed test lint typecheck check compose-up compose-down

help:
	@echo "install    install backend and console dependencies"
	@echo "api        run the API with reload on 127.0.0.1:8000"
	@echo "console    run the Vite console on 127.0.0.1:5173"
	@echo "migrate    apply Alembic migrations"
	@echo "seed       load the demo organization, nodes and machines"
	@echo "test       run the pytest suite"
	@echo "check      ruff + mypy + pytest"
	@echo "compose-up start the full stack with Docker Compose"

install:
	python -m pip install -e ".[dev]"
	cd frontend && npm install

api:
	python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

console:
	cd frontend && npm run dev

migrate:
	alembic upgrade head

seed:
	python scripts/seed_data.py

test:
	python -m pytest -q

lint:
	python -m ruff check app tests
	python -m ruff format --check app tests

typecheck:
	python -m mypy app

check: lint typecheck test

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down
