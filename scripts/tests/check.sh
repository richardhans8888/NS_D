#!/usr/bin/env bash
# Connection check, every link: login -> project -> datasets -> a real GEDI count -> a map tile.
. "$(dirname "$0")/../lib.sh"
set +e
need_venv
cd "$ROOT/backend"
"$PY" -m app.check
