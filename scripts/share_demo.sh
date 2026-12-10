#!/usr/bin/env bash
# Optional, explicit public sharing. Run only with synthetic data and HTTPS cookies.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v cloudflared >/dev/null || { echo 'Install cloudflared from its official distribution first.'; exit 1; }
echo 'Public synthetic demo only. Start the app separately with COOKIE_SECURE=true.'
exec cloudflared tunnel --url "http://127.0.0.1:${APP_PORT:-8000}"
