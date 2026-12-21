#!/usr/bin/env bash
# Smoke test: health URL and one real page. Usage: ./smoke.sh https://<campus-url>
set -euo pipefail
URL="${1:?base url}"
curl -fsS --retry 5 --retry-delay 3 --retry-connrefused "$URL/health" | grep -q '"status":"ok"'
curl -fsS "$URL/signup" | grep -q "Create your workspace"
echo "smoke ok: $URL"
