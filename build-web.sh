#!/usr/bin/env bash
# Rebuild the web app after editing frontend/src (needs Node.js 18+).
# Not needed just to run the app: frontend/dist is already built.
set -euo pipefail
cd "$(dirname "$0")/frontend"
npm install
npm run build
echo "Built -> frontend/dist. Restart run.sh."
