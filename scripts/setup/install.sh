#!/usr/bin/env bash
# One-time setup: Python virtual environment, libraries and the .env file.
. "$(dirname "$0")/../lib.sh"
cd "$ROOT"
BASE=$(command -v python3.12 || command -v python3.11 || command -v python3.13 || command -v python3)
echo "Using $BASE ($($BASE --version))"
[ -d .venv ] || "$BASE" -m venv .venv
"$PIP" install --quiet --upgrade pip
"$PIP" install --quiet -r backend/requirements.txt
[ -f .env ] || cp .env.example .env
done_msg "Setup done. Next: make login"
