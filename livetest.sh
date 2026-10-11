#!/usr/bin/env bash
# Pulls every live disaster feed once and measures carbon -> outputs/live-test.json
set -uo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/python -m app.livetest
