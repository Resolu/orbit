# Orbit — single verification command is `make test` (lint + typing + tests).
# Frontend tooling (ui/) has its own toolchain and is wired in phase 04.

.PHONY: test lint typecheck format

test: lint typecheck
	uv run pytest

lint:
	uv run ruff check core/src sdk/src tests
	uv run ruff format --check core/src sdk/src tests

typecheck:
	uv run mypy

format:
	uv run ruff format core/src sdk/src tests
	uv run ruff check --fix core/src sdk/src tests

.PHONY: demo-slice

# 04-08 — the vertical-slice scripted demonstration (reference journey of
# prompts/README.md §6, replayable in one command).
demo-slice:
	uv run python scripts/demo_vertical_slice.py
