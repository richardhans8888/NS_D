#!/usr/bin/env bash
# Puts the NusaCarbon app running on this Mac on the internet with a free Cloudflare link
# (no account, no card). The link works while this window stays open and the Mac is awake.
#   bash share.sh          start the app if needed, then print a public https://….trycloudflare.com link
# Ctrl+C stops sharing. The link changes every time you start this.
set -uo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8000}"
BIN=".bin/cloudflared"

# 1. cloudflared (one small download, kept in .bin/)
if command -v cloudflared >/dev/null 2>&1; then BIN="$(command -v cloudflared)"
elif [ ! -x "$BIN" ]; then
  mkdir -p .bin
  ARCH=$(uname -m); [ "$ARCH" = "arm64" ] && A=arm64 || A=amd64
  echo "Downloading cloudflared ($A) …"
  curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-${A}.tgz" -o .bin/cf.tgz \
    && tar -xzf .bin/cf.tgz -C .bin && rm -f .bin/cf.tgz && chmod +x "$BIN" \
    || { echo "Download failed. Install with Homebrew instead:  brew install cloudflared"; exit 1; }
fi

# 2. the app (started in the background if it is not running yet)
if ! curl -fsS "http://localhost:${PORT}/api/ping" >/dev/null 2>&1; then
  echo "Starting the app on port ${PORT} …"
  (cd backend && nohup ../.venv/bin/uvicorn app.main:app --port "${PORT}" --proxy-headers > ../outputs/share-server.log 2>&1 &)
  for i in $(seq 1 30); do curl -fsS "http://localhost:${PORT}/api/ping" >/dev/null 2>&1 && break; sleep 1; done
fi
curl -fsS "http://localhost:${PORT}/api/ping" >/dev/null 2>&1 || { echo "The app did not start: see outputs/share-server.log"; exit 1; }

# 3. the public link; caffeinate keeps the Mac awake while sharing
echo
echo "Sharing http://localhost:${PORT} . Look for the line with  https://…trycloudflare.com  below."
echo "Anyone with that link can open NusaCarbon and sign in. Ctrl+C to stop."
echo
exec caffeinate -i "$BIN" tunnel --no-autoupdate --url "http://localhost:${PORT}"
