#!/usr/bin/env python3
"""A stand-in for the cloud API + vdc-containers, to test controller.py with no cluster.

    python3 fake_vdc.py 18900 &
    VDC_API=http://127.0.0.1:18900 VDC_CONTAINERS=http://127.0.0.1:18900/addon/containers \
    VDC_USER=x VDC_PASS=x ROUTER_TOKEN=t REACH=internal python3 ../router/controller.py

Test hooks:  curl -X POST localhost:18900/__load/50     every router counts 50 req/s from now
             curl -X POST localhost:18900/__kill/ctr-paas-1   that host stops answering (laptop pulled)
It places containers like the real service: the fullest ready host that fits, a new host
(up to MAX_HOSTS) when none does. Hosts have 768 MB for containers (medium flavor - 256).
"""
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18900
MAX_HOSTS, HOST_MB, HOST_BOOT, CTR_START = 4, 768, 3.0, 1.0
L = threading.Lock()
hosts, ctrs, ports, jobs, confs = {}, {}, {}, {}, {}
dead = set()
load = {"rps": 0.0, "t": time.time(), "total": 0.0}
nhost = [0]


def later(s, fn):
    threading.Timer(s, fn).start()


def job(kind):
    jid = f"{kind}-{len(jobs) + 1}"
    jobs[jid] = {"id": jid, "state": "finished", "error": None, "log": []}
    return {"job": jid, "status_url": f"/addon/containers/jobs/{jid}"}


def free(h):
    return HOST_MB - sum(c["mem_mb"] for c in ctrs.values() if c["host"] == h)


def place(c):
    with L:
        fits = [h for h in sorted(hosts) if hosts[h]["status"] == "ready" and free(h) >= c["mem_mb"]]
        if fits:
            h = min(fits, key=free)
        elif len([h for h in hosts.values() if h["status"] != "deleting"]) < MAX_HOSTS:
            nhost[0] += 1
            h = f"ctr-paas-{nhost[0]}"
            hosts[h] = {"name": h, "ip": f"10.100.20.{9 + nhost[0]}", "status": "creating", "mem_mb": 1024}
            later(HOST_BOOT, lambda: hosts[h].update(status="ready"))
            c["_wait"] = True
        else:
            c["status"], c["error"] = "error", "no host has room and the tenant has the most hosts allowed"
            return
        c["host"] = h
        used = {c2["ports"][0]["host_port"] for c2 in ctrs.values() if c2["host"] == h and c2 is not c and c2["ports"]}
        hp = next(p for p in range(20000, 21000) if p not in used)
        if c["name"].endswith("-router"):
            c["address"], hp = "127.0.0.1", PORT          # so REACH=internal reads our fake stub_status
        else:
            c["address"] = hosts[h]["ip"]
        c["ports"] = [{"port": c["_port"], "protocol": "tcp", "host_port": hp}]
    later(HOST_BOOT + CTR_START if c.pop("_wait", False) else CTR_START, lambda: c.update(status="running"))


def state(c):
    if c["host"] in dead or not c["host"] or hosts.get(c["host"], {}).get("status") != "ready":
        return "unknown"
    return "running" if c["status"] == "running" else "created"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return {}

    def do_GET(self):
        p = self.path
        if p == "/__router/status":
            now = time.time()
            load["total"] += load["rps"] * (now - load["t"]); load["t"] = now
            txt = f"Active connections: 1\nserver accepts handled requests\n 1 1 {int(load['total'])}\nReading: 0\n"
            self.send_response(200); self.end_headers(); self.wfile.write(txt.encode()); return
        if p == "/tenant/ports":
            return self.send(200, list(ports.values()))
        if p.startswith("/addon/containers/jobs/"):
            return self.send(200, jobs[p.rsplit("/", 1)[1]])
        if p == "/addon/containers/hosts":
            return self.send(200, [dict(h, containers=[c["name"] for c in ctrs.values() if c["host"] == h["name"]], stacks=[])
                                   for h in hosts.values()])
        if p.startswith("/addon/containers"):
            out = [dict({k: v for k, v in c.items() if not k.startswith("_")}, state=state(c)) for c in ctrs.values()]
            return self.send(200, out)
        self.send(404, {"detail": "not found"})

    def do_POST(self):
        p, b = self.path, self.body()
        if p == "/auth/token":
            return self.send(200, {"access_token": "t"})
        m = re.fullmatch(r"/__load/([\d.]+)", p)
        if m:
            now = time.time(); load["total"] += load["rps"] * (now - load["t"]); load["t"] = now
            load["rps"] = float(m.group(1)); return self.send(200, load)
        m = re.fullmatch(r"/__kill/(.+)", p)
        if m:
            dead.add(m.group(1)); return self.send(200, sorted(dead))
        if p == "/tenant/ports":
            cp = b.get("campus_port") or next(x for x in range(47000, 48000) if x not in ports)
            if cp in ports:
                return self.send(409, {"detail": f"campus port {cp} taken"})
            ports[cp] = {"campus_port": cp, "protocol": "tcp", "tenant": "paas", "target": b["target"],
                         "port": b["port"], "connect": f"10.0.0.1:{cp}"}
            return self.send(201, ports[cp])
        if p == "/addon/containers":
            if b["name"] in ctrs:
                return self.send(409, {"detail": "exists"})
            c = {"name": b["name"], "image": b["image"], "env": b.get("env", {}), "mem_mb": b.get("mem_mb", 256),
                 "status": "creating", "host": None, "address": None, "ports": [], "error": None,
                 "created": time.strftime("%H:%M:%S"), "_port": (b.get("ports") or [80])[0]}
            ctrs[c["name"]] = c
            threading.Thread(target=place, args=(c,)).start()
            return self.send(202, job("container-create"))
        m = re.fullmatch(r"/addon/containers/([^/]+)/exec", p)
        if m:
            confs[m.group(1)] = re.findall(r"server (\S+) max_fails", b["command"][-1])
            return self.send(200, {"exit_code": 0, "output": "reloaded"})
        self.send(404, {"detail": "not found"})

    def do_DELETE(self):
        p = self.path
        m = re.fullmatch(r"/tenant/ports/(\d+)", p)
        if m:
            ports.pop(int(m.group(1)), None); return self.send(204)
        m = re.fullmatch(r"/addon/containers/hosts/(.+)", p)
        if m:
            h = m.group(1)
            if any(c["host"] == h for c in ctrs.values()):
                return self.send(409, {"detail": "still runs containers"})
            hosts[h]["status"] = "deleting"
            later(1.0, lambda: hosts.pop(h, None))
            return self.send(202, job("host-delete"))
        m = re.fullmatch(r"/addon/containers/([^/]+)", p)
        if m and m.group(1) in ctrs:
            c = ctrs[m.group(1)]
            if c["status"] in ("creating", "deleting"):
                return self.send(409, {"detail": f"{c['name']} is {c['status']}"})
            c["status"] = "deleting"
            later(1.0, lambda: ctrs.pop(c["name"], None))
            return self.send(202, job("container-delete"))
        self.send(404, {"detail": "not found"})


if __name__ == "__main__":
    print(f"fake vdc on :{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
