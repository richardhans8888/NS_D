#!/usr/bin/env bash
# Like `make run`, but restarts the server whenever a Python file changes (for editing code).
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT/backend"
exec "$ROOT/.venv/bin/uvicorn" app.main:app --reload --reload-dir app --reload-dir ml --port "${PORT:-8000}"
