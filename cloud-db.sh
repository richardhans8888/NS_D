#!/usr/bin/env bash
# Move the database to the cloud (Supabase / Neon / any Postgres):
#   bash cloud-db.sh "postgresql://postgres.xxxx:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
set -uo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/python -m app.clouddb "$@"
