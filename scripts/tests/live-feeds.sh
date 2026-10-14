#!/usr/bin/env bash
# Pull every live disaster feed once and measure the carbon in each impact zone -> outputs/live-test.json
. "$(dirname "$0")/../lib.sh"
set +e
need_venv
cd "$ROOT/backend"
"$PY" -m app.livetest
