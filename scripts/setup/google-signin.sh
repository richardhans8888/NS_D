#!/usr/bin/env bash
# Turn on "Continue with Google" by saving the OAuth client to .env.
#   google-signin.sh "CLIENT_ID.apps.googleusercontent.com" "CLIENT_SECRET"
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT"
[ $# -ge 2 ] || { echo 'Usage: make google-signin ID="CLIENT_ID" SECRET="CLIENT_SECRET"'; exit 1; }
[ -f .env ] || cp .env.example .env
"$PY" - "$1" "$2" <<'PYCODE'
import re, sys
from pathlib import Path
cid, secret = sys.argv[1].strip(), sys.argv[2].strip()
if not cid.endswith(".apps.googleusercontent.com"):
    sys.exit("That does not look like a Google client ID (it should end in .apps.googleusercontent.com).")
env = Path(".env"); body = env.read_text()
for k, v in (("GOOGLE_CLIENT_ID", cid), ("GOOGLE_CLIENT_SECRET", secret)):
    line = f"{k}={v}"
    body = re.sub(rf"^{k}=.*$", line, body, flags=re.M) if re.search(rf"^{k}=", body, re.M) else body.rstrip() + "\n" + line + "\n"
env.write_text(body)
print("Google sign-in saved to .env. Restart the app: make run")
PYCODE
