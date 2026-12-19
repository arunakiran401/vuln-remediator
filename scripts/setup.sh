#!/usr/bin/env bash
# One-time local setup: Python venv, backend deps, Playwright browser, UI build.
set -euo pipefail
cd "$(dirname "$0")/.."
# pick the newest Python >= 3.9 available (macOS system python3 is 3.9)
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3 python3.9; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "Need Python 3.9+ (e.g. brew install python@3.12)"; exit 1; }
echo "Using $($PY --version) ($PY)"
rm -rf .venv
"$PY" -m venv .venv
. .venv/bin/activate
pip install -q --upgrade pip
pip install -q -e ".[ai,dev]"
python -m playwright install chromium || echo "!! Playwright browser download failed — set portal.browser_channel: chrome (or msedge) to use your installed browser"
if [ ! -f web/dist/index.html ]; then (cd web && npm ci && npm run build); fi
[ -f remediator.yaml ] || cp remediator.example.yaml remediator.yaml
echo
echo "Done. Next:"
echo "  source .venv/bin/activate"
echo "  remediator ui --demo      # try it with the mock portal, no credentials"
echo "  remediator ui             # real mode: edit remediator.yaml, export GITHUB_TOKEN (+ ANTHROPIC_API_KEY)"
