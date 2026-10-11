#!/usr/bin/env bash
# The go/no-go footprint count for all 28 cases -> outputs/gedi_counts_box40.csv
#   ./count.sh               all cases
#   ./count.sh --batch 1     cases 1-10
#   ./count.sh --box-km 60   bigger box
set -uo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/python -m app.count "$@"
