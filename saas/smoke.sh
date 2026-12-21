#!/usr/bin/env bash

set -euo pipefail
URL="${1:?base url}"

curl -fsS --retry 24 --retry-delay 5 --retry-all-errors "$URL/health" | grep -q '"status":"ok"'
curl -fsS "$URL/signup" | grep -q "Create your workspace"
echo "smoke ok: $URL"
