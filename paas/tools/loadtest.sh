#!/usr/bin/env bash
# Load test for the D4 graph. Run on a campus PC (not the main PC: its own port forwards don't work there).
#   ./loadtest.sh http://<lab-pc>:47100/
# workers (-c) x requests/s per worker (-q) = the rate cap, so the run is repeatable.
set -euo pipefail
URL="$1"
mkdir -p loadtest-out
echo "$(date +%T) phase 1: idle 60 s";              sleep 60
echo "$(date +%T) phase 2: light, ~10 req/s, 60 s";  hey -z 60s  -c 5  -q 2 "$URL" > loadtest-out/light.txt
echo "$(date +%T) phase 3: heavy, ~100 req/s, 180 s"; hey -z 180s -c 20 -q 5 "$URL" > loadtest-out/heavy.txt
echo "$(date +%T) phase 4: stop, watch it scale down, 300 s"; sleep 300
echo "$(date +%T) done; results in loadtest-out/"
grep -h "Requests/sec" loadtest-out/*.txt || true
