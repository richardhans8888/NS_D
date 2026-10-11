#!/usr/bin/env bash
# Tests every link: login -> project -> datasets -> a real GEDI count -> a map tile.
set -uo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/python -m app.check
