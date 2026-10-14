#!/usr/bin/env bash
# Start NusaCarbon on http://localhost:8000 (Ctrl+C to stop). Stops an earlier copy first.
. "$(dirname "$0")/../lib.sh"
set +e
need_venv
cd "$ROOT/backend"
PORT="${PORT:-8000}"

if pgrep -f "app.main:app" >/dev/null 2>&1; then
  echo "Stopping the previous NusaCarbon server ..."
  pkill -f "app.main:app" 2>/dev/null
fi
for i in 1 2 3 4 5 6 7 8 9 10; do                       # wait until the port is really free
  BUSY="$(lsof -ti tcp:${PORT} -sTCP:LISTEN 2>/dev/null || true)"
  [ -z "${BUSY}" ] && break
  if [ "${i}" -ge 4 ]; then
    if ps -o command= -p ${BUSY} 2>/dev/null | grep -q "app.main:app"; then
      kill -9 ${BUSY} 2>/dev/null
    else
      echo "Port ${PORT} is used by another program. Starting on port 8010 instead."
      PORT=8010; break
    fi
  fi
  sleep 1
done

need_pkg numpy "numpy>=1.26"
echo "Starting NusaCarbon on http://localhost:${PORT}"
( sleep 3 && open "http://localhost:${PORT}" 2>/dev/null || true ) &
exec "$ROOT/.venv/bin/uvicorn" app.main:app --port "${PORT}"     # no --reload (lighter); make dev while editing code
