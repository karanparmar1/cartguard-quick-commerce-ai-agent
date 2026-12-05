.PHONY: setup install run doctor test mutation smoke eval lint format check clean

PY ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

setup:  ## one command: venv, install, .env, health check
	./scripts/setup.sh

install:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e ".[dev]"

run:
	$(BIN)/adk web .

doctor:
	$(BIN)/cartguard doctor --mcp

test:
	$(BIN)/python -m pytest

mutation:  ## sabotage each guardrail; the suite must catch every one
	$(BIN)/python scripts/mutation_check.py

eval:  ## live, read-only: real model + real platform on adversarial prompts (needs key + login)
	$(BIN)/python scripts/live_eval.py

smoke:  ## clean-room install of the built package, then exercise it
	./scripts/smoke_install.sh

lint:
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

format:
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

check: lint test

clean:
	rm -rf .pytest_cache .ruff_cache .coverage build dist *.egg-info
	find . -name __pycache__ -type d -not -path "./$(VENV)/*" -prune -exec rm -rf {} +
