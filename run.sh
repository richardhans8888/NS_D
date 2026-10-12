#!/usr/bin/env bash
# Starts NusaCarbon Private Technologies on http://localhost:8000  (Ctrl+C to stop)
set -uo pipefail
cd "$(dirname "$0")/backend"
PORT="${PORT:-8000}"

# Stop any earlier copy of this app, and wait until the port is really free.
if pgrep -f "app.main:app" >/dev/null 2>&1; then
  echo "Stopping the previous NusaCarbon server ..."
  pkill -f "app.main:app" 2>/dev/null
fi
for i in 1 2 3 4 5 6 7 8 9 10; do
  BUSY="$(lsof -ti tcp:${PORT} -sTCP:LISTEN 2>/dev/null || true)"
  [ -z "${BUSY}" ] && break
  if [ "${i}" -ge 4 ]; then
    if ps -o command= -p ${BUSY} 2>/dev/null | grep -q "app.main:app"; then
      kill -9 ${BUSY} 2>/dev/null
    else
      echo "Port ${PORT} is used by another program. Starting on port 8010 instead."
      PORT=8010
      break
    fi
  fi
  sleep 1
done

../.venv/bin/python -c "import numpy" 2>/dev/null || { echo "Installing numpy (crown segmentation) ..."; ../.venv/bin/pip install --quiet "numpy>=1.26"; }

echo "Starting NusaCarbon on http://localhost:${PORT}"
( sleep 3 && open "http://localhost:${PORT}" 2>/dev/null || true ) &
exec ../.venv/bin/uvicorn app.main:app --port "${PORT}"   # no --reload: lighter on the laptop (bash dev.sh while editing)
