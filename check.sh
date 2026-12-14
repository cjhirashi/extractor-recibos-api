#!/usr/bin/env bash
# Compuerta local: formato, lint y pruebas. Se detiene en el primer fallo.
set -euo pipefail
cd "$(dirname "$0")"
PY=".venv/bin/python"
$PY -m ruff format --check .
$PY -m ruff check .
.venv/bin/pytest -q  # el mismo comando que el CI, para que no haya diferencias
