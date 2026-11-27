.PHONY: check check-fast lint types test ui golden-twice

check: lint types test ui

check-fast: lint types
	uv run pytest -q -n auto --ignore=tests/golden

lint:
	uv run ruff check .
	uv run ruff format --check .

types:
	uv run mypy

test:
	uv run pytest -q -n auto

ui:
	uv run python tools/ui_manifest.py

# Determinism across processes (TST's determinism workflow): the golden files twice.
golden-twice:
	uv run pytest tests/golden tests/determinism -q 
	uv run pytest tests/golden tests/determinism -q 
