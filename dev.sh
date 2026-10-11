#!/usr/bin/env bash
# Like run.sh, but restarts the server whenever a Python file changes (for editing code).
set -euo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/uvicorn app.main:app --reload --reload-dir app --reload-dir ml --port 8000
