#!/usr/bin/env bash
# Sign in to Earth Engine with your Google account. A browser tab opens; approve it.
# The login is saved to ~/.config/earthengine/credentials.
. "$(dirname "$0")/../lib.sh"
need_venv
"$PY" - <<'PYCODE'
import ee
ee.Authenticate(auth_mode="localhost", force=True)
print("\nSigned in. Next: make check")
PYCODE
