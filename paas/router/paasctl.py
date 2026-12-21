#!/usr/bin/env python3
"""paasctl: a STARTER CLI for the PaaS (the deploy owners own and extend this).

It only edits apps.json (the desired state) and reads status; controller.py does the work.
That keeps every command idempotent: running `deploy` twice with the same image changes nothing.

  paasctl.py deploy APP IMAGE [--port 80] [--mem 400] [--replicas 2] [--campus-port 47100]
  paasctl.py scale APP N                    fixed replica count (autoscale off)
  paasctl.py autoscale APP MIN MAX TARGET_RPS
  paasctl.py env APP KEY=VALUE [...]        (KEY= removes a variable); triggers a rolling update
  paasctl.py list
  paasctl.py status APP
  paasctl.py logs APP [--tail 50]
  paasctl.py delete APP
  paasctl.py wait APP [--timeout 600]       until all replicas run the current image (CI/CD)

Environment: VDC_API, VDC_CONTAINERS, VDC_USER, VDC_PASS, PAAS_APPS (default apps.json)
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vdcpaas as vp  # noqa: E402

APPS = os.environ.get("PAAS_APPS", "apps.json")


def main():
    ap = argparse.ArgumentParser(description="PaaS CLI (starter)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy"); d.add_argument("app"); d.add_argument("image")
    d.add_argument("--port", type=int); d.add_argument("--mem", type=int); d.add_argument("--replicas", type=int)
    d.add_argument("--campus-port", type=int)
    s = sub.add_parser("scale"); s.add_argument("app"); s.add_argument("n", type=int)
    a = sub.add_parser("autoscale"); a.add_argument("app"); a.add_argument("min", type=int)
    a.add_argument("max", type=int); a.add_argument("target_rps", type=float)
    e = sub.add_parser("env"); e.add_argument("app"); e.add_argument("pairs", nargs="+")
    sub.add_parser("list")
    st = sub.add_parser("status"); st.add_argument("app")
    lg = sub.add_parser("logs"); lg.add_argument("app"); lg.add_argument("--tail", type=int, default=50)
    de = sub.add_parser("delete"); de.add_argument("app")
    w = sub.add_parser("wait"); w.add_argument("app"); w.add_argument("--timeout", type=int, default=600)
    o = ap.parse_args()

    apps = vp.load_apps(APPS)
    if o.cmd == "deploy":
        cur = apps.get(o.app, {})
        cur["image"] = o.image
        for k, v in (("port", o.port), ("mem_mb", o.mem), ("replicas", o.replicas), ("campus_port", o.campus_port)):
            if v is not None:
                cur[k] = v
        apps[o.app] = cur
        vp.save_apps(APPS, apps)
        print(f"{o.app}: image {o.image} (the controller rolls it out)")
    elif o.cmd == "scale":
        need(apps, o.app)
        apps[o.app]["replicas"] = o.n
        apps[o.app].setdefault("autoscale", {})["enabled"] = False
        vp.save_apps(APPS, apps)
        print(f"{o.app}: {o.n} replicas, autoscale off")
    elif o.cmd == "autoscale":
        need(apps, o.app)
        apps[o.app]["autoscale"] = dict(enabled=True, min=o.min, max=o.max, target_rps=o.target_rps)
        vp.save_apps(APPS, apps)
        print(f"{o.app}: autoscale {o.min}-{o.max} replicas at {o.target_rps} req/s each")
    elif o.cmd == "env":
        need(apps, o.app)
        env = apps[o.app].setdefault("env", {})
        for pair in o.pairs:
            k, _, v = pair.partition("=")
            if v == "":
                env.pop(k, None)
            else:
                env[k] = v
        vp.save_apps(APPS, apps)
        print(f"{o.app}: env {sorted(env)} (rolling update follows)")
    elif o.cmd == "delete":
        if apps.pop(o.app, None) is None:
            sys.exit(f"no app {o.app}")
        vp.save_apps(APPS, apps)
        print(f"{o.app}: removed; the controller deletes its containers and URL")
    else:
        v = vp.Vdc.from_env()
        if o.cmd == "list":
            cs = v.ctr("GET", "?state=true", timeout=120)
            ports = v.cloud("GET", "/tenant/ports")
            for app, spec in sorted(apps.items()):
                reps = vp.replicas_of(app, cs)
                up = sum(1 for c in reps if c.get("state") == "running")
                print(f"{app:20} {spec['image']:40} replicas {up}/{len(reps)}  {url(app, cs, ports)}")
        elif o.cmd == "status":
            cs = v.ctr("GET", "?state=true", timeout=120)
            for c in [c for c in cs if c["name"] == f"{o.app}-router"] + vp.replicas_of(o.app, cs):
                print(f"{c['name']:24} {c['status']:9} {c.get('state', ''):8} {c.get('host') or '-':14} "
                      f"{vp.upstream_addr(c) or '-':22} {c['image']}")
        elif o.cmd == "logs":
            for c in vp.replicas_of(o.app, v.ctr("GET")):
                print(f"==> {c['name']} <==")
                print(v.ctr("GET", f"/{c['name']}/logs?tail={o.tail}").get("logs", ""))
        elif o.cmd == "wait":
            need(apps, o.app)
            want = apps[o.app]["image"]
            end = time.time() + o.timeout
            while time.time() < end:
                reps = vp.replicas_of(o.app, v.ctr("GET", "?state=true", timeout=120))
                ok = [c for c in reps if c["image"] == want and c.get("state") == "running"]
                if reps and len(ok) == len(reps):
                    print(f"{o.app}: {len(ok)} replica(s) on {want}")
                    return
                time.sleep(5)
            sys.exit(f"{o.app}: not rolled out after {o.timeout} s")


def need(apps, app):
    if app not in apps:
        sys.exit(f"no app {app}: deploy it first")


def url(app, cs, ports):
    r = next((c for c in cs if c["name"] == f"{app}-router"), None)
    if not r:
        return "(no router yet)"
    p = next((p for p in ports if p["target"] == r.get("host") and p["port"] == vp.host_port(r)), None)
    return f"http://{p['connect']}/" if p else "(no campus port yet)"


if __name__ == "__main__":
    main()
