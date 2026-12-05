#!/usr/bin/env bash
# One-command setup: venv + install + .env + health check.
#   ./scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PYTHON:-python3}"

fail() { echo "✗ $1" >&2; exit 1; }

command -v "$PY" >/dev/null || fail "python3 not found. Install Python 3.11+ from https://www.python.org"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || fail "Python 3.11+ required (found $("$PY" --version)). Set PYTHON=/path/to/python3.11"
command -v npx >/dev/null || fail "Node.js (npx) not found. Install from https://nodejs.org"

echo "→ Creating virtual environment (.venv)"
"$PY" -m venv .venv
echo "→ Installing CartGuard and dev tools"
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -e ".[dev]"

echo "→ Configuring your Gemini API key"
.venv/bin/cartguard init

echo "→ Checking the setup"
.venv/bin/cartguard doctor

cat <<'EOF'

Setup complete. Next:
  source .venv/bin/activate
  adk web .            # open http://127.0.0.1:8000 and choose "cartguard"

Handy: cartguard config | cartguard models | cartguard doctor --mcp | make check
EOF
