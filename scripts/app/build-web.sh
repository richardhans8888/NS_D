#!/usr/bin/env bash
# Rebuild the web app after editing frontend/src (needs Node.js 18+). frontend/dist is already built for normal use.
. "$(dirname "$0")/../lib.sh"
cd "$ROOT/frontend"
npm install
npm run build
done_msg "Built -> frontend/dist. Restart the app: make run"
