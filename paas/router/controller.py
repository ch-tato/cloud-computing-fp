#!/usr/bin/env python3
"""PaaS router & scaling controller (owner: PaaS router and scaling).

Every INTERVAL seconds it compares apps.json (what we want) with the container service
(what runs) and fixes the difference:

  1. lost host      a container host whose containers all answer "unknown" for DEAD_AFTER s
                    is treated as gone (laptop pulled): its containers are deleted, then the
                    host itself, so the container service stops placing things on it.
  2. router         every app has <app>-router (nginx:alpine, expose internal) and ONE campus
                    port booked through the cloud API, pinned to apps.json "campus_port" so
                    the URL survives the router being recreated.
  3. upstreams      the router's nginx config lists the running replicas; the controller serves
                    it on CONF_URL/<router>.conf and the router pulls it every 2 s, reloading
                    only when it changes (the kit's exec takes one-word commands only).
  4. scaling        requests/s from the router's counter -> desired replicas (fast up,
                    one step down after DOWN_STABLE s of low load).
  5. converge       create / delete replicas until the count matches; a changed image or env
                    is rolled out one replica at a time (new one first, old one after).
  6. log            one CSV row per app per tick (the D4 graph and metering read it).

Only the cloud API and the container service are used (rule 2). Run it on a machine that is
never pulled: the CI runner campus PC (REACH=campus) or the main PC (REACH=internal).
"""
import csv
import http.server
import json
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vdcpaas as vp  # noqa: E402

E = os.environ.get
APPS_FILE     = E("PAAS_APPS", "apps.json")
CSV_PATH      = E("CSV_PATH", "scaler.csv")
TOKEN         = E("ROUTER_TOKEN") or sys.exit("set ROUTER_TOKEN (any random string)")
REACH         = E("REACH", "campus")              # campus: read routers on <lab-pc>:<campus port>
LAB_PC        = E("LAB_PC", "")                   # internal: on <host ip>:<host port> (main PC only)
INTERVAL      = float(E("INTERVAL", "5"))
DEAD_AFTER    = float(E("DEAD_AFTER", "30"))
UP_COOLDOWN   = float(E("UP_COOLDOWN", "30"))
DOWN_STABLE   = float(E("DOWN_STABLE", "90"))
DOWN_COOLDOWN = float(E("DOWN_COOLDOWN", "60"))
ROUTER_IMAGE  = E("ROUTER_IMAGE", "nginx:alpine")
REAP_EMPTY_AFTER = float(E("REAP_EMPTY_AFTER", "0"))   # >0: delete hosts empty this long (agree with role 5!)
MIN_HOSTS     = int(E("MIN_HOSTS", "1"))
CONF_PORT     = int(E("CONF_PORT", "18080"))      # routers pull their nginx config from here
CONF_URL      = E("CONF_URL") or sys.exit("set CONF_URL, e.g. http://10.28.78.160:18080 (this PC, as the routers reach it)")

DEFAULTS = dict(port=80, env={}, mem_mb=400, cpus=0.5, replicas=2, campus_port=None,
                autoscale=dict(enabled=False, min=2, max=4, target_rps=20))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def write_row(row):
    new = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


class Controller:
    def __init__(self, vdc):
        self.v = vdc
        self.unknown_since = {}     # container name -> first time its state was "unknown"
        self.confs = {}             # router name -> nginx config it should pull (served by serve_confs)
        self.scale = {}             # app -> scaler state
        self.empty_since = {}       # host -> first time it was seen empty
        self.lost = set()           # hosts we decided are gone, until they are deleted

    # ------------------------------------------------------------------ one pass
    def tick(self):
        now = time.time()
        apps = {a: {**DEFAULTS, **s, "autoscale": {**DEFAULTS["autoscale"], **s.get("autoscale", {})}}
                for a, s in vp.load_apps(APPS_FILE).items()}
        cs = self.v.ctr("GET", "?state=true", timeout=120)      # every container + live state
        hosts = self.v.ctr("GET", "/hosts")
        ports = self.v.cloud("GET", "/tenant/ports")
        blocked = self.handle_lost_hosts(now, cs, hosts, ports)
        n_hosts = sum(1 for h in hosts if h["status"] != "deleting")

        for app, spec in apps.items():
            try:
                self.one_app(now, app, spec, cs, ports, blocked, n_hosts)
            except vp.VdcError as e:
                log(app, "error:", e)
        self.delete_removed_apps(apps, cs, ports)
        if REAP_EMPTY_AFTER > 0 and not blocked:
            self.reap_empty_hosts(now, hosts)

    # ------------------------------------------------------------------ 1. lost hosts
    def handle_lost_hosts(self, now, cs, hosts, ports):
        for c in cs:
            if c["status"] == "running" and c.get("state") == "unknown":
                self.unknown_since.setdefault(c["name"], now)
            else:
                self.unknown_since.pop(c["name"], None)
        dead = set()
        for h in hosts:
            on_h = [c for c in cs if c.get("host") == h["name"] and c["status"] == "running"]
            if on_h and all(now - self.unknown_since.get(c["name"], now) >= DEAD_AFTER for c in on_h):
                dead.add(h["name"])
        blocked = False
        for h in hosts:
            if h["name"] not in dead and not (h["status"] == "ready" and h["name"] in self.lost):
                continue
            self.lost.add(h["name"])
            left = [c for c in cs if c.get("host") == h["name"]]
            for c in left:
                if c["status"] in ("running", "stopped", "error"):
                    log(f"LOST HOST {h['name']}: deleting {c['name']}")
                    self.v.ctr("DELETE", f"/{c['name']}", ok404=True)
            for p in ports:                       # router campus ports that pointed at it
                if p["target"] == h["name"]:
                    self.v.cloud("DELETE", f"/tenant/ports/{p['campus_port']}", ok404=True)
            if not left and h["status"] == "ready":
                log(f"LOST HOST {h['name']}: deleting the host")
                try:
                    self.v.ctr("DELETE", f"/hosts/{h['name']}")
                except vp.VdcError as e:
                    log("host delete:", e)
            if h["status"] == "ready":
                blocked = True                    # don't create anything until it's out of the way
        self.lost &= {h["name"] for h in hosts if h["status"] == "ready"}
        return blocked

    # ------------------------------------------------------------------ 2-6. one app
    def one_app(self, now, app, spec, cs, ports, blocked, n_hosts):
        by_name = {c["name"]: c for c in cs}
        reps = vp.replicas_of(app, cs)
        rname = f"{app}-router"
        router = by_name.get(rname)
        live = [c for c in reps if c["status"] == "running" and c.get("state") == "running"]
        action = []

        def outdated(c):
            return c["image"] != spec["image"] or (c.get("env") or {}) != spec["env"]

        # --- replicas whose creation failed: delete, they are recreated next tick
        for c in reps:
            if c["status"] == "error":
                log(app, f"{c['name']} failed ({c.get('error')}): deleting it")
                self.v.ctr("DELETE", f"/{c['name']}", ok404=True)
        reps = [c for c in reps if c["status"] != "error"]

        # --- desired count (4)
        desired, rps = self.desired(now, app, spec, router, ports, len([c for c in reps if c["status"] != "deleting"]))

        # --- which replica to drop this tick (decided first, so the router stops using it before)
        active = [c for c in reps if c["status"] != "deleting"]
        drop = None
        if len(active) > desired:
            cands = [c for c in active if c["status"] != "creating"]
            broken = [c for c in cands if c not in live]
            old = [c for c in cands if c in live and outdated(c)]
            if broken:
                drop = broken[-1]
            elif old and len(live) - 1 >= desired:
                drop = old[0]
            elif cands and len(live) - 1 >= desired:
                drop = cands[-1]

        # --- router (2) and its upstreams (3)
        ups = [vp.upstream_addr(c) for c in live if c is not drop and vp.upstream_addr(c)]
        if router is None:
            if not blocked:
                log(app, "creating router")
                self.v.ctr("POST", "", {"name": rname, "image": ROUTER_IMAGE, "ports": [80],
                                        "expose": "internal", "mem_mb": 64, "cpus": 0.25,
                                        "command": vp.router_command(f"{CONF_URL}/{rname}.conf", TOKEN)})
                action.append("router:create")
        elif router["status"] == "running" and router.get("state") == "running":
            self.ensure_campus_port(app, spec, router, ports)
            conf = vp.render_nginx(ups, TOKEN)
            if self.confs.get(rname) != conf:
                self.confs[rname] = conf
                log(app, "router upstreams:", " ".join(ups) or "(none)")
        elif router["status"] == "error":
            self.v.ctr("DELETE", f"/{rname}", ok404=True)

        # --- converge (5)
        if drop is not None:
            log(app, f"deleting {drop['name']}")
            self.v.ctr("DELETE", f"/{drop['name']}", ok404=True)
            action.append(f"del:{drop['name']}")
        elif not blocked:
            creating = [c for c in active if c["status"] == "creating"]
            missing = desired - len(active)
            # rolling update: one extra new replica while an outdated one is still live
            if missing <= 0 and not creating and any(outdated(c) for c in active):
                missing = 1
            used = {vp.replica_index(app, c["name"]) for c in vp.replicas_of(app, cs)}
            k = 1
            for _ in range(max(0, missing)):
                while k in used:
                    k += 1
                used.add(k)
                name = f"{app}-{k}"
                log(app, f"creating {name} ({spec['image']})")
                self.v.ctr("POST", "", {"name": name, "image": spec["image"], "env": spec["env"],
                                        "ports": [spec["port"]], "expose": "internal",
                                        "mem_mb": spec["mem_mb"], "cpus": spec["cpus"]})
                action.append(f"new:{name}")

        write_row(dict(ts=round(now, 1), app=app, rps=round(rps, 2) if rps is not None else "",
                       rps_smoothed=round(self.scale[app]["ewma"], 2), replicas=len(active), live=len(live),
                       desired=desired, container_hosts=n_hosts, action=" ".join(action)))

    def ensure_campus_port(self, app, spec, router, ports):
        hp = vp.host_port(router)
        if any(p["target"] == router["host"] and p["port"] == hp for p in ports):
            return
        body = {"target": router["host"], "port": hp}
        if spec.get("campus_port"):
            body["campus_port"] = int(spec["campus_port"])
            # a stale booking of our own port (old router) must go first
            for p in ports:
                if p["campus_port"] == body["campus_port"]:
                    self.v.cloud("DELETE", f"/tenant/ports/{p['campus_port']}", ok404=True)
        r = self.v.cloud("POST", "/tenant/ports", body)
        log(app, f"URL: http://{r['connect']}/   (router {router['host']}:{hp})")
        if not spec.get("campus_port"):
            log(app, f"tip: put \"campus_port\": {r['campus_port']} in apps.json to keep this URL forever")

    # ------------------------------------------------------------------ 4. autoscaler
    def desired(self, now, app, spec, router, ports, current):
        a = spec["autoscale"]
        s = self.scale.setdefault(app, dict(prev=None, prev_t=None, ewma=0.0, want=None,
                                            last_up=0.0, last_down=0.0, low_since=None))
        rps = None
        if router and router.get("state") == "running":
            try:
                total = vp.router_requests(self.router_url(router, ports), TOKEN)
                if s["prev"] is not None and total >= s["prev"]:
                    rps = (total - s["prev"]) / max(0.001, now - s["prev_t"])
                s["prev"], s["prev_t"] = total, now          # a counter reset skips one sample
            except Exception as e:                           # noqa: BLE001
                log(app, "router status:", e)
        if rps is not None:
            s["ewma"] = 0.5 * rps + 0.5 * s["ewma"]
        if not a["enabled"]:
            return int(spec["replicas"]), rps
        lo, hi = int(a["min"]), int(a["max"])
        if s["want"] is None:
            s["want"] = max(lo, min(hi, current or lo))
        target = max(lo, min(hi, math.ceil(s["ewma"] / float(a["target_rps"])) or lo))
        if target > s["want"]:
            s["low_since"] = None
            if now - s["last_up"] >= UP_COOLDOWN:
                log(app, f"SCALE UP {s['want']} -> {target} ({s['ewma']:.1f} req/s)")
                s["want"], s["last_up"] = target, now
        elif target < s["want"]:
            s["low_since"] = s["low_since"] or now
            if now - s["low_since"] >= DOWN_STABLE and now - s["last_down"] >= DOWN_COOLDOWN:
                log(app, f"SCALE DOWN {s['want']} -> {s['want'] - 1} ({s['ewma']:.1f} req/s)")
                s["want"] -= 1
                s["last_down"], s["low_since"] = now, now
        else:
            s["low_since"] = None
        return s["want"], rps

    def router_url(self, router, ports):
        hp = vp.host_port(router)
        if REACH == "internal":
            return f"http://{router['address']}:{hp}"
        p = next((p for p in ports if p["target"] == router["host"] and p["port"] == hp), None)
        if not p:
            raise vp.VdcError(404, "router has no campus port yet")
        return f"http://{LAB_PC or p['connect'].split(':')[0]}:{p['campus_port']}"

    # ------------------------------------------------------------------ housekeeping
    def delete_removed_apps(self, apps, cs, ports):
        """containers named <x>-router / <x>-<k> whose app is no longer in apps.json"""
        for c in cs:
            n = c["name"]
            if n.endswith("-router") and n[:-7] not in apps and c["status"] != "deleting":
                for p in ports:
                    if p["target"] == c.get("host") and p["port"] == vp.host_port(c):
                        self.v.cloud("DELETE", f"/tenant/ports/{p['campus_port']}", ok404=True)
                log(f"app {n[:-7]} removed: deleting its router")
                self.v.ctr("DELETE", f"/{n}", ok404=True)
                for r in cs:
                    if vp.replica_index(n[:-7], r["name"]) is not None and r["status"] != "deleting":
                        self.v.ctr("DELETE", f"/{r['name']}", ok404=True)

    def reap_empty_hosts(self, now, hosts):
        ready = [h for h in hosts if h["status"] == "ready"]
        for h in ready:
            if h["containers"] or h["stacks"]:
                self.empty_since.pop(h["name"], None)
                continue
            self.empty_since.setdefault(h["name"], now)
            if now - self.empty_since[h["name"]] >= REAP_EMPTY_AFTER and len(ready) > MIN_HOSTS:
                log(f"empty host {h['name']} for {REAP_EMPTY_AFTER:.0f} s: deleting it")
                self.v.ctr("DELETE", f"/hosts/{h['name']}", ok404=True)
                self.empty_since.pop(h["name"], None)
                return                                   # one per tick


def serve_confs(confs):
    """GET /<router>.conf with header X-Router-Token -> that router's nginx config"""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            conf = confs.get(self.path.strip("/").removesuffix(".conf"))
            if self.headers.get("X-Router-Token") != TOKEN:
                code, body = 403, b"forbidden\n"
            elif conf is None:
                code, body = 404, b"no config yet\n"
            else:
                code, body = 200, conf.encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("0.0.0.0", CONF_PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def main():
    c = Controller(vp.Vdc.from_env())
    serve_confs(c.confs)
    log(f"controller: apps from {APPS_FILE}, CSV {CSV_PATH}, every {INTERVAL:.0f} s, reach routers via {REACH}, "
        f"router configs on :{CONF_PORT} ({CONF_URL})")
    while True:
        t = time.time()
        try:
            c.tick()
        except Exception as e:                               # noqa: BLE001  keep going whatever happens
            log("tick failed:", e)
        time.sleep(max(0.5, INTERVAL - (time.time() - t)))


if __name__ == "__main__":
    main()
