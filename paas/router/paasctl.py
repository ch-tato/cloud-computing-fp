#!/usr/bin/env python3
"""paasctl: a STARTER CLI for the PaaS (the deploy owners own and extend this).

It only edits apps.json (the desired state) and reads status; controller.py does the work.
That keeps every command idempotent: running `deploy` twice with the same image changes nothing.

  paasctl.py deploy APP IMAGE|GIT-URL[#branch] [--port 80] [--mem 400] [--replicas 2] [--campus-port 47100]
  paasctl.py scale APP N                    fixed replica count (autoscale off)
  paasctl.py autoscale APP MIN MAX TARGET_RPS
  paasctl.py env APP KEY=VALUE [...]        (KEY= removes a variable); triggers a rolling update
  paasctl.py list
  paasctl.py status APP
  paasctl.py logs APP [--tail 50]
  paasctl.py delete APP
  paasctl.py wait APP [--timeout 600]       until all replicas run the current image (CI/CD)

A git URL is cloned, built with docker and pushed to PAAS_REGISTRY/<app>:<commit> (default ghcr.io/ch-tato;
the package must be public, container hosts pull without a login), then deployed like an image.

Environment: VDC_API, VDC_CONTAINERS, VDC_USER, VDC_PASS, PAAS_APPS (default apps.json), PAAS_REGISTRY
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vdcpaas as vp  # noqa: E402

APPS = os.environ.get("PAAS_APPS", "apps.json")

# limits of this cluster: 5 container hosts per tenant (vdc_containers.py --max-hosts 5), a medium host
# has 1024 - 256 MB for containers, campus ports 47000-47999 are the edge's tenant ports
APP_NAME = re.compile(r"^[a-z][a-z0-9-]{0,19}$")
ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_REPLICAS = 4
CAMPUS_PORTS = range(47000, 48000)
MEM_MB = range(64, 769)


def is_git(src):
    return src.startswith(("https://", "git@")) or src.split("#")[0].endswith(".git")


def build_from_git(app, src):
    """git URL[#branch] -> clone, docker build, push to PAAS_REGISTRY; returns the image (tag = commit)"""
    registry = os.environ.get("PAAS_REGISTRY", "ghcr.io/ch-tato")
    url, _, ref = src.partition("#")
    with tempfile.TemporaryDirectory() as d:
        code, nologin = os.path.join(d, "code"), os.path.join(d, "nologin")
        step("git", "clone", "-q", "--depth", "1", *(["--branch", ref] if ref else []), "--", url, code)
        image = f"{registry}/{app}:{step('git', '-C', code, 'rev-parse', '--short', 'HEAD')}"
        print(f"{app}: building {url} -> {image}", flush=True)
        step("docker", "build", "-q", "-t", image, code)
        step("docker", "push", "-q", image)
        # container hosts pull without a login: check that before the controller tries, and fails, forever
        step("docker", "--config", nologin, "manifest", "inspect", image,
             hint=f"{image} is pushed but not public: open the package's settings on GitHub, set its visibility "
                  "to public, then deploy again")
    return image


def step(*cmd, hint=None):
    # no git prompt: a private or mistyped repository must fail, not wait for a password.
    # BuildKit: off by default in Docker 20.10, and many Dockerfiles need it (RUN --mount)
    p = subprocess.run(cmd, capture_output=True, text=True,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0", DOCKER_BUILDKIT="1"))
    if p.returncode:
        sys.exit(f"paasctl deploy: {hint or ' '.join(cmd[:2]) + ' failed: ' + (p.stderr or p.stdout).strip()[-400:]}")
    return p.stdout.strip()


def check(o, apps):
    """refuse bad input before apps.json is touched; exits with a message"""
    def bad(msg):
        sys.exit(f"paasctl {o.cmd}: {msg}")

    if o.cmd != "deploy":
        if o.cmd in ("scale", "autoscale", "env"):
            need(apps, o.app)
    elif not APP_NAME.match(o.app) or re.search(r"-(router|\d+)$", o.app):
        bad(f"app name {o.app!r}: 1-20 of a-z 0-9 -, starting with a letter, "
            "not ending in -router or -<number> (those are its containers' names)")
    elif not o.image or any(ch.isspace() for ch in o.image):
        bad(f"image {o.image!r}: e.g. nginxdemos/hello:plain-text, or a git URL with a Dockerfile")
    elif o.app not in apps and o.campus_port is None:
        bad(f"new app {o.app}: give --campus-port (47000-47999), its URL is http://<lab-pc>:<port>/")
    elif o.campus_port is not None and o.campus_port not in CAMPUS_PORTS:
        bad(f"--campus-port {o.campus_port}: must be 47000-47999")
    elif o.campus_port is not None and (other := next(
            (a for a, s in apps.items() if a != o.app and s.get("campus_port") == o.campus_port), None)):
        bad(f"--campus-port {o.campus_port} is already used by app {other}")
    elif o.port is not None and not 1 <= o.port <= 65535:
        bad(f"--port {o.port}: the app's port inside the container, 1-65535")
    elif o.mem is not None and o.mem not in MEM_MB:
        bad(f"--mem {o.mem}: {MEM_MB.start}-{MEM_MB.stop - 1} MB (a container host has 768 MB for containers)")
    elif o.replicas is not None and not 1 <= o.replicas <= MAX_REPLICAS:
        bad(f"--replicas {o.replicas}: 1-{MAX_REPLICAS}")
    if o.cmd == "scale" and not 1 <= o.n <= MAX_REPLICAS:
        bad(f"{o.n} replicas: 1-{MAX_REPLICAS} (5 container hosts, the router needs room too)")
    if o.cmd == "autoscale" and not (1 <= o.min <= o.max <= MAX_REPLICAS and o.target_rps > 0):
        bad(f"want 1 <= MIN <= MAX <= {MAX_REPLICAS} and TARGET_RPS > 0")
    if o.cmd == "env":
        for pair in o.pairs:
            k, eq, _ = pair.partition("=")
            if not eq or not ENV_KEY.match(k):
                bad(f"{pair!r}: KEY=VALUE (KEY= removes it), KEY of A-Z a-z 0-9 _")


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
    check(o, apps)
    if o.cmd == "deploy":
        if is_git(o.image):
            o.image = build_from_git(o.app, o.image)
            apps = vp.load_apps(APPS)   # the build takes minutes: keep what a pipeline deployed meanwhile
            check(o, apps)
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
            spec = apps[o.app]
            want, want_env = spec["image"], spec.get("env") or {}
            auto = spec.get("autoscale") or {}
            count = auto.get("min", 2) if auto.get("enabled") else spec.get("replicas", 2)  # controller defaults
            end = time.time() + o.timeout
            while time.time() < end:
                reps = vp.replicas_of(o.app, v.ctr("GET", "?state=true", timeout=120))
                # env too: after `env` the replicas are rolled like after a new image
                ok = [c for c in reps if c["image"] == want and (c.get("env") or {}) == want_env
                      and c.get("state") == "running"]
                if reps and len(ok) == len(reps) and len(ok) >= count:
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
