#!/bin/bash
# Build the PaaS from an empty tenant, on the runner (pc-campus). Run it again: nothing changes.
#   ./paas/up.sh            (no sudo: the controller is a systemd user unit, so the CI runner can run this)
set -euo pipefail
set -a; . "$HOME/paas.env"; set +a
cd "$(dirname "$0")/.."
"$HOME/paas-venv/bin/python" cloud2023/iac-lab/vdc.py apply -y -f paas/tenant.yaml
"$HOME/paas-venv/bin/ansible-playbook" "$@" paas/site.yml
