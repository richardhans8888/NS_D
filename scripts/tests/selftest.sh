#!/usr/bin/env bash
# One real Earth Engine analysis end to end -> outputs/selftest.json
. "$(dirname "$0")/../lib.sh"
set +e
need_venv
cd "$ROOT/backend"
"$PY" -m app.selftest
