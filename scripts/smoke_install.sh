#!/usr/bin/env bash
# Clean-room install smoke test: builds a wheel from the working tree, installs it into a throwaway
# venv (outside the repo, so nothing resolves to the source tree) and exercises the shipped package.
# Needs no network access to any shop and no API key.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Build from a copy so the repo is never polluted with build/ or *.egg-info.
mkdir "$TMP/src"
cp -R "$ROOT/cartguard" "$ROOT/pyproject.toml" "$ROOT/README.md" "$ROOT/LICENSE" "$TMP/src/"
find "$TMP/src" -name __pycache__ -type d -prune -exec rm -rf {} +

python3 -m venv "$TMP/venv"
"$TMP/venv/bin/pip" install -q --disable-pip-version-check "$TMP/src"

cd "$TMP" # leave the repo so imports cannot fall back to source
"$TMP/venv/bin/cartguard" providers >/dev/null
"$TMP/venv/bin/python" - <<'PY'
from cartguard.compare import ReadOnlyGateway, parse_pack  # shipped in the wheel
from cartguard.agent import build_agent
from cartguard.config import resolve
from cartguard.providers import ProviderUnavailableError, UnknownProviderError, list_providers

assert {p.id for p in list_providers()} >= {"zepto", "swiggy_instamart", "bigbasket", "blinkit"}
assert parse_pack("1 pack (500 ml)").amount == 500

for provider in ("zepto", "swiggy_instamart"):
    agent = build_agent(resolve(env={"CARTGUARD_PROVIDER": provider, "GOOGLE_API_KEY": "x"})[0])
    assert isinstance(agent.tools[0].tool_filter, list), provider

for provider, expected in (("blinkit", ProviderUnavailableError), ("nope", UnknownProviderError)):
    try:
        build_agent(resolve(env={"CARTGUARD_PROVIDER": provider, "GOOGLE_API_KEY": "x"})[0])
    except expected:
        pass
    else:
        raise SystemExit(f"{provider} should have failed closed")
print("smoke install OK")
PY
