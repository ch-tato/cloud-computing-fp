#!/usr/bin/env python3
"""Request counters -> per-round amounts for vdc_meter.py (a "command" metric of kind "amount").

The router and the SaaS /usage endpoint only give running totals. The meter wants the amount
used since its last round, one line per value:  TENANT NAME VALUE.  This script keeps the last
total it saw in a small state file and prints the difference.

  usage_delta.py router --app saas:47100        requests served by the app's router
  usage_delta.py saas   --app saas:47100        requests per SaaS customer (GET /usage)

Rules (see provider/runbook.md, section 5):
  * First run ever (no state file): prints 0 and remembers the total, so history is not billed.
  * A total that went DOWN (router recreated, counter reset) counts the new total as the amount.
  * A name never seen before, once state exists, counts its whole total (it started after us).
  * An endpoint that fails is skipped and its state is left alone: the next round catches up.
  * --dry-run reads and prints but never writes state. Use it for every manual test, because
    a real run (also the meter's --check) advances the state.
  * Tokens are read from files (default ~/.router-token, ~/.usage-token), never from the
    command line or the repo. Hosts and the tenant name come from LAB_PC and PAAS_TENANT.
"""
import argparse
import fcntl
import json
import os
import re
import sys
import urllib.request


def http_get(url, header, token, timeout=5):
    req = urllib.request.Request(url, headers={header: token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()


def parse_stub_status(text):
    """nginx stub_status: 3rd number of line 3 = requests served since the router started"""
    try:
        return int(text.splitlines()[2].split()[2])
    except (IndexError, ValueError):
        raise ValueError("unexpected router status format")


def parse_usage(text):
    """{"app":..., "customers":[{"id":..., "requests":N}, ...]}  ->  {id: N}"""
    try:
        data = json.loads(text)
        return {str(c["id"]): int(c["requests"]) for c in data["customers"]}
    except (ValueError, KeyError, TypeError):
        raise ValueError("unexpected /usage format")


def compute_delta(prev, cur, seeded):
    if prev is None:
        return cur if seeded else 0
    return cur - prev if cur >= prev else cur


def label(text):
    return re.sub(r"\s+", "-", str(text).strip()) or "unknown"


class State:
    """{key: {"last": total}} in <dir>/<kind>.json, locked for the whole run (not in dry-run)."""

    def __init__(self, directory, kind, dry_run):
        self.dir = os.path.expanduser(directory)
        self.path = os.path.join(self.dir, kind + ".json")
        self.dry = dry_run
        self.lock = None
        self.updates = {}

    def __enter__(self):
        if not self.dry:
            os.makedirs(self.dir, mode=0o700, exist_ok=True)
            self.lock = open(self.path + ".lock", "w")
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.seeded = os.path.exists(self.path)
        try:
            with open(self.path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        return self

    def delta(self, key, cur):
        prev = self.data.get(key, {}).get("last")
        self.updates[key] = cur
        return compute_delta(prev, cur, self.seeded)

    def __exit__(self, *exc):
        if not self.dry and exc[0] is None:
            for k, v in self.updates.items():
                self.data[k] = {"last": v}
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.data, f, indent=1, sort_keys=True)
            os.replace(tmp, self.path)
        if self.lock:
            self.lock.close()
        return False


def read_secret(path):
    try:
        with open(os.path.expanduser(path)) as f:
            s = f.read().strip()
    except OSError as e:
        raise SystemExit(f"usage_delta: cannot read {path}: {e.strerror}")
    if not s:
        raise SystemExit(f"usage_delta: {path} is empty")
    return s


def targets(specs, apps_file):
    """--app NAME[:PORT] -> [(name, port)]; no --app = every app of apps.json that has a port"""
    apps = None

    def from_file():
        nonlocal apps
        if apps is None:
            try:
                with open(os.path.expanduser(apps_file)) as f:
                    apps = json.load(f)
            except (OSError, ValueError) as e:
                raise SystemExit(f"usage_delta: cannot read apps file {apps_file}: {e}")
        return apps

    out, skipped = [], []
    for spec in specs or sorted(from_file()):
        name, _, port = spec.partition(":")
        if not port:
            port = from_file().get(name, {}).get("campus_port")
        if isinstance(port, str) and port.isdigit():
            port = int(port)
        if isinstance(port, int):
            out.append((name, port))
        else:
            skipped.append(name)
    return out, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["router", "saas"])
    ap.add_argument("--app", action="append", metavar="NAME[:PORT]",
                    help="app and its campus port; without a port it is read from --apps")
    ap.add_argument("--apps", default=os.environ.get("PAAS_APPS", "apps.json"))
    ap.add_argument("--lab-pc", default=os.environ.get("LAB_PC", ""), help="host that serves the campus ports")
    ap.add_argument("--tenant", default=os.environ.get("PAAS_TENANT", ""), help="PaaS tenant name")
    ap.add_argument("--token-file")
    ap.add_argument("--state-dir", default=os.environ.get("METER_STATE_DIR", "~/.meter-state"))
    ap.add_argument("--timeout", type=float, default=5)
    ap.add_argument("--dry-run", action="store_true", help="print only; do not touch the state")
    a = ap.parse_args(argv)
    if not a.lab_pc:
        ap.error("set --lab-pc or LAB_PC")
    if not a.tenant:
        ap.error("set --tenant or PAAS_TENANT")
    if a.mode == "saas" and not a.app:
        ap.error("saas mode needs --app")

    default_file = "ROUTER_TOKEN_FILE" if a.mode == "router" else "USAGE_TOKEN_FILE"
    token = read_secret(a.token_file or os.environ.get(
        default_file, "~/.router-token" if a.mode == "router" else "~/.usage-token"))
    tlist, skipped = targets(a.app, a.apps)
    for name in skipped:
        print(f"usage_delta: {name}: no campus port, skipped", file=sys.stderr)

    lines, errors = [], []
    with State(a.state_dir, a.mode, a.dry_run) as st:
        for name, port in tlist:
            base = f"http://{a.lab_pc}:{port}"
            try:
                if a.mode == "router":
                    total = parse_stub_status(http_get(base + "/__router/status", "X-Router-Token", token, a.timeout))
                    lines.append((label(name), st.delta(name, total)))
                else:
                    per = parse_usage(http_get(base + "/usage", "X-Usage-Token", token, a.timeout))
                    for cid, n in sorted(per.items()):
                        lines.append((label(cid), st.delta(f"{name}/{cid}", n)))
            except Exception as e:  # one app down must not stop the others
                errors.append(name)
                print(f"usage_delta: {name}: {type(e).__name__}: {e}", file=sys.stderr)
    for lbl, d in lines:
        print(f"{a.tenant} {lbl} {d}")
    return 1 if errors and not lines else 0


if __name__ == "__main__":
    sys.exit(main())
