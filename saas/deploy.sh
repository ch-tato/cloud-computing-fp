#!/usr/bin/env bash
# Deploy the SaaS through the PaaS CLI (paasctl) only. Never calls docker or hubctl.
# Usage: ./deploy.sh <app-name> <image:tag>
# Env:   PAAS (CLI command, e.g. "python3 paas/router/paasctl.py"), CAMPUS_PORT (e.g. 47100),
#        DATABASE_URL, SECRET_KEY, METRICS_TOKEN, USAGE_TOKEN
# Safe to run twice: paasctl deploy only edits the desired state; the controller does the rest.
set -euo pipefail
APP="${1:?app name}"; IMAGE="${2:?image}"
PAAS="${PAAS:-paasctl}"
: "${CAMPUS_PORT:?set CAMPUS_PORT (campus port of the app, e.g. 47100)}"
: "${DATABASE_URL:?set DATABASE_URL (shared Postgres)}"
: "${SECRET_KEY:?set SECRET_KEY (same on every replica)}"

# deploy first: paasctl env refuses an app that does not exist yet
$PAAS deploy "$APP" "$IMAGE" --port 8000 --campus-port "$CAMPUS_PORT"
$PAAS env "$APP" "DATABASE_URL=$DATABASE_URL" "SECRET_KEY=$SECRET_KEY" \
      "METRICS_TOKEN=${METRICS_TOKEN:-}" \
      "USAGE_TOKEN=${USAGE_TOKEN:-}" "APP_NAME=$APP"
$PAAS wait "$APP"
