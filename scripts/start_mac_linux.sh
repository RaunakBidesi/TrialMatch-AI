#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v python3 >/dev/null || { echo 'Python 3.10+ is required. Install Python from python.org.'; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
[[ -d .venv ]] || python3 -m venv .venv
if [[ "${TRIALMATCH_SKIP_INSTALL:-0}" != 1 ]]; then
  .venv/bin/python -m pip install pip==26.2
  .venv/bin/python -m pip install -r requirements.txt
fi
[[ -f .env ]] || cp .env.example .env
exec .venv/bin/python scripts/launch.py "$@"
