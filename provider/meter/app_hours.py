#!/usr/bin/env python3
"""App-hours per PaaS app, a "command" metric for vdc_meter.py (kind gauge, per hour).

Counts the RUNNING containers of each app and prints one line per app: TENANT APP N.
The meter multiplies N by the round length, so the quantity is container-hours of that app
(replicas + router). Runs on the hub PC, like containers.py: the meter sets VDC_TOKEN and
VDC_CONTAINERS is the container service address.

  app_hours.py --app saas --app saas-staging --group saas-db=saas

A container belongs to app A when its name is  A-<number>  (replica) or  A-router.
Longest app name wins, so saas-staging-2 is a replica of saas-staging, not of saas.
A container that matches no app (the database, for example) is counted under its own name,
or under the app given with --group NAME=APP.
"""
import argparse
import json
import os
import re
import sys
import urllib.request


def fetch(url, token):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    return json.load(urllib.request.urlopen(req, timeout=60))


def classify(name, apps, groups):
    for app in sorted(apps, key=len, reverse=True):
        if re.fullmatch(re.escape(app) + r"-(\d+|router)", name):
            return app
    return groups.get(name, name)


def count_by_app(containers, apps, groups, tenant=None):
    counts = {}
    for c in containers:
        if c.get("status") != "running":          # failed or creating containers are not billed
            continue
        if tenant and c.get("tenant") != tenant:
            continue
        key = (c["tenant"], classify(c["name"], apps, groups))
        counts[key] = counts.get(key, 0) + 1
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", action="append", required=True, help="PaaS app name (repeat)")
    ap.add_argument("--group", action="append", default=[], metavar="NAME=APP",
                    help="count the container NAME under APP (for example saas-db=saas)")
    ap.add_argument("--tenant", help="only this tenant")
    a = ap.parse_args(argv)
    groups = {}
    for g in a.group:
        name, sep, app = g.partition("=")
        if not sep or not name or not app:
            ap.error(f"--group wants NAME=APP, got {g!r}")
        groups[name] = app
    base = os.environ.get("VDC_CONTAINERS", "http://127.0.0.1:8091")
    token = os.environ.get("VDC_TOKEN")
    if not token:
        sys.exit("app_hours: VDC_TOKEN is not set (the meter sets it)")
    for (tenant, app), n in sorted(count_by_app(fetch(base + "/addon/containers", token), a.app, groups, a.tenant).items()):
        print(tenant, re.sub(r"\s+", "-", app), n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
