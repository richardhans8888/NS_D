#!/usr/bin/env bash
# Sign in to Earth Engine with your Google account. A browser tab opens;
# approve it, and the login is saved to ~/.config/earthengine/credentials.
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/python - <<'PY'
import ee
ee.Authenticate(auth_mode="localhost", force=True)
print("\nSigned in. Next: ./check.sh")
PY
