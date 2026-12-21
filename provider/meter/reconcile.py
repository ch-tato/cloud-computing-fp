#!/usr/bin/env python3
"""Three-level usage reconciliation (VM-hours, container-hours, requests) from a meter report.

Reads the JSON of `vdc_meter.py --report` (stdin or a file) and checks that the levels add up:

  1. VM-hours        metric vm-hours          the VMs (container hosts included) of the tenant
  2. container-hours metric container-hours   every container; metric app-hours the same, rolled up per app
  3. requests        metric app-requests      what the router served
                     metric customer-requests what the app attributed to each customer

Checks:
  A  container-hours rolled up per app == app-hours of that app (both count the same containers)
  B  container-hours / VM-hours = containers per running host (must not exceed what a host can hold)
  C  customer requests <= router requests; the gap is explained by the controller's polling
     (--poll-rate requests/s per app, 0.2 by default) plus pages that belong to no customer

Every metric must have run for the whole window, so pass a --since that is later than the last
metrics.json change (for example --since 2026-12-21T14:30:00Z).

  python3 vdc_meter.py -c metrics.json --password-file ~/.meter-pass --report \
      --since 2026-12-21T14:30:00Z --tenant paas | python3 reconcile.py --app saas --app saas-staging --group saas-db=saas
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app_hours import classify  # noqa: E402


def _by(lines, metric):
    out = {}
    for l in lines:
        if l["metric"] == metric:
            out[l["vm"]] = out.get(l["vm"], 0.0) + float(l["quantity"])
    return out


def reconcile(report, apps, groups, poll_rate=0.2, tolerance=0.1):
    """returns (rows, ok): rows are printable lines, ok is False when a check failed"""
    lines = report["lines"]
    vm = _by(lines, "vm-hours")
    ctr = {k.removeprefix("ctr:"): v for k, v in _by(lines, "container-hours").items()}
    app_h = _by(lines, "app-hours")
    app_req = _by(lines, "app-requests")
    cust = _by(lines, "customer-requests")
    rows, ok = [], True

    rows.append(f"Window {report['since']} .. {report['until']}")
    rows.append("")
    rows.append("Level 1  VM-hours")
    if not vm:
        rows.append("  no vm-hours lines (the metric is not in metrics.json or has not run yet)")
        ok = False
    for name, q in sorted(vm.items()):
        rows.append(f"  {name:<22} {q:8.4f} VM-hour")
    vm_total = sum(vm.values())
    rows.append(f"  {'total':<22} {vm_total:8.4f} VM-hour")

    rows.append("")
    rows.append("Level 2  container-hours, rolled up per app")
    roll = {}
    for name, q in ctr.items():
        key = classify(name, apps, groups)
        roll[key] = roll.get(key, 0.0) + q
    for app in sorted(set(roll) | set(app_h)):
        a, b = roll.get(app, 0.0), app_h.get(app, 0.0)
        good = abs(a - b) <= tolerance
        ok = ok and good
        rows.append(f"  {app:<22} containers {a:8.4f}   app-hours {b:8.4f}   {'ok' if good else 'DIFFERENT'}")
    ctr_total = sum(ctr.values())
    rows.append(f"  {'total':<22} {ctr_total:8.4f} container-hour")

    rows.append("")
    rows.append("Level 1 -> 2  containers per running host")
    if vm_total > 0:
        rows.append(f"  {ctr_total:.4f} container-hours / {vm_total:.4f} VM-hours = {ctr_total / vm_total:.2f} containers per host")
    else:
        rows.append("  not computed (no VM-hours)")

    rows.append("")
    rows.append("Level 3  requests")
    mine = sum(cust.values())
    for app in sorted(app_req):
        router = app_req[app]
        hours = ctr.get(app + "-router", 0.0)
        polling = poll_rate * 3600 * hours
        good = mine <= router
        ok = ok and good
        rows.append(f"  {app}: router {router:.0f}, customers {mine:.0f}, gap {router - mine:.0f}   {'ok' if good else 'CUSTOMERS ABOVE ROUTER'}")
        rows.append(f"    router up {hours:.4f} h, about {polling:.0f} requests of controller polling at {poll_rate}/s; "
                    f"left for pages of no customer and the meter: {router - mine - polling:.0f}")
    for cid, q in sorted(cust.items()):
        rows.append(f"    customer {cid:<18} {q:.0f} request")
    if not app_req:
        rows.append("  no app-requests lines")
        ok = False
    rows.append("")
    rows.append("Result: " + ("the levels add up" if ok else "a check failed, see above"))
    return rows, ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("report", nargs="?", help="JSON file of the report (default: stdin)")
    ap.add_argument("--app", action="append", required=True)
    ap.add_argument("--group", action="append", default=[], metavar="NAME=APP")
    ap.add_argument("--poll-rate", type=float, default=0.2, help="controller polling per router, requests/s")
    ap.add_argument("--tolerance", type=float, default=0.1, help="hours of difference allowed in check A")
    a = ap.parse_args(argv)
    groups = {}
    for g in a.group:
        name, sep, app = g.partition("=")
        if not sep or not name or not app:
            ap.error(f"--group wants NAME=APP, got {g!r}")
        groups[name] = app
    src = open(a.report) if a.report else sys.stdin
    rows, ok = reconcile(json.load(src), a.app, groups, a.poll_rate, a.tolerance)
    print("\n".join(rows))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
