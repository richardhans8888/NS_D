# Shared by every NusaCarbon script: the repository root, the Python environment, and step headers.
# Sourced, not run:  . "$(dirname "$0")/../lib.sh"
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
PIP="$ROOT/.venv/bin/pip"
export PYTHONDONTWRITEBYTECODE=1

step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
done_msg() { printf '\n\033[32m%s\033[0m\n' "$*"; }

need_venv() {
  [ -x "$PY" ] || { echo "No Python environment yet. Run: make setup"; exit 1; }
}

# need_pkg <import name> <pip spec...>: install a library into the environment the first time it is needed
need_pkg() {
  local mod="$1"; shift
  "$PY" -c "import $mod" 2>/dev/null || { echo "Installing $* ..."; "$PIP" install --quiet "$@"; }
}
