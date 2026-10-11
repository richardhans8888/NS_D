#!/usr/bin/env bash
# Turn on "Continue with Google":
#   bash google-signin.sh "CLIENT_ID.apps.googleusercontent.com" "CLIENT_SECRET"
set -euo pipefail
cd "$(dirname "$0")"
if [ $# -lt 2 ]; then
  echo "Usage: bash google-signin.sh \"CLIENT_ID\" \"CLIENT_SECRET\""
  exit 1
fi
[ -f .env ] || cp .env.example .env
.venv/bin/python - "$1" "$2" <<'PY'
import re, sys
from pathlib import Path
cid, secret = sys.argv[1].strip(), sys.argv[2].strip()
if not cid.endswith(".apps.googleusercontent.com"):
    print("That does not look like a Google client ID (it should end in .apps.googleusercontent.com)."); sys.exit(1)
env = Path(".env"); body = env.read_text()
for k, v in (("GOOGLE_CLIENT_ID", cid), ("GOOGLE_CLIENT_SECRET", secret)):
    line = f"{k}={v}"
    body = re.sub(rf"^{k}=.*$", line, body, flags=re.M) if re.search(rf"^{k}=", body, re.M) else body.rstrip() + "\n" + line + "\n"
env.write_text(body)
print("Google sign-in saved to .env. Restart the app: bash run.sh")
PY
