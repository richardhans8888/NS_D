#!/usr/bin/env bash
# Runs one real Earth Engine analysis end to end -> outputs/selftest.json
set -uo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/python -m app.selftest
