#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd "$(dirname "$0")/.."
uv sync --locked
ruff check skills tests scripts
ruff format --check skills tests scripts
pyright
uv run --locked python -B -m unittest discover -s tests -v
uv run --locked python -B scripts/check_distribution.py .
