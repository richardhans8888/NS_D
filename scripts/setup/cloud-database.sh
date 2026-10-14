#!/usr/bin/env bash
# Move accounts, projects and runs to a cloud Postgres (Supabase, Neon, Cloud SQL) and write DATABASE_URL to .env.
#   cloud-database.sh "postgresql://postgres.xxxx:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT/backend"
"$PY" -m app.clouddb "$@"
