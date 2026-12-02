ifeq ($(OS),Windows_NT)
PYTHON ?= py -3
BACKEND_PYTHON ?= .venv/Scripts/python.exe
else
PYTHON ?= python3
BACKEND_PYTHON ?= .venv/bin/python
endif

BACKEND = cd backend && "$(BACKEND_PYTHON)"
FRONTEND = cd frontend && npm
MIGRATE = $(BACKEND) -m alembic upgrade head
export NEXT_TELEMETRY_DISABLED := 1

.PHONY: setup test lint format coverage run-api run-ui discover-demo audit

setup:
	cd backend && $(PYTHON) -m venv .venv
	$(BACKEND) -m pip install -e ".[dev]"
	$(FRONTEND) ci

test:
	$(BACKEND) -m pytest
	$(FRONTEND) test

lint:
	$(BACKEND) -m ruff check .
	$(BACKEND) -m ruff format --check .
	$(FRONTEND) run lint

format:
	$(BACKEND) -m ruff format .

coverage:
	$(BACKEND) -m coverage run -m pytest
	$(BACKEND) -m coverage report --show-missing

run-api:
	$(MIGRATE)
	$(BACKEND) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log

run-ui:
	$(FRONTEND) run dev -- --hostname 127.0.0.1

discover-demo: export ANALYSIS_MODE = local_only
discover-demo: export TEST_DATASET_PATH = backend/data/test_dataset/dataset.json
discover-demo:
	$(MIGRATE)
	$(BACKEND) -m cli run --mode test --phrase "K12 B2B Sales" --posts 5 --export-dir exports/demo

audit:
	$(BACKEND) -m cli audit
