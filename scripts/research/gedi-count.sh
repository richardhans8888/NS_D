#!/usr/bin/env bash
# GEDI go/no-go footprint count for all 28 stress-test cases -> outputs/gedi_counts_box40.csv
#   gedi-count.sh               all cases
#   gedi-count.sh --batch 1     cases 1-10
#   gedi-count.sh --box-km 60   bigger box
. "$(dirname "$0")/../lib.sh"
set +e
need_venv
cd "$ROOT/backend"
"$PY" -m app.count "$@"
