#!/usr/bin/env bash
# One-time setup: Python virtual environment + libraries.
set -euo pipefail
cd "$(dirname "$0")"
PY=$(command -v python3.12 || command -v python3.11 || command -v python3.13 || command -v python3)
echo "Using $PY ($($PY --version))"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r backend/requirements.txt
[ -f .env ] || cp .env.example .env
echo "Setup done. Next: ./auth.sh"
