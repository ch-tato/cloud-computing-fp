"""vdcpaas: shared client + helpers for the PaaS on vdc-containers.

Rule 2 of the brief: the PaaS talks ONLY to
  * the cloud API          (POST /auth/token, GET/POST/DELETE /tenant/ports)
  * the container service  (/addon/containers ...)
with a normal tenant account. Never hubctl, never docker on a host.

Naming convention (shared with paasctl.py and controller.py):
  <app>-router      the app's nginx router container (stock nginx:alpine)
  <app>-<k>         replica k of the app (k = 1, 2, ...)
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request


class VdcError(Exception):
    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


class Vdc:
    """Tiny client for the cloud API and the container service, with re-login."""

    def __init__(self, api, containers, user, password, timeout=90):
        self.api = api.rstrip("/")
        self.ctr_base = containers.rstrip("/")          # e.g. http://<lab-pc>:8091/addon/containers
        self.user, self.password, self.timeout = user, password, timeout
        self.token, self.token_t = None, 0.0

    @classmethod
    def from_env(cls):
        e = os.environ
        return cls(e.get("VDC_API", "http://127.0.0.1:36100"),
                   e.get("VDC_CONTAINERS", e.get("VDC_API", "http://127.0.0.1:36100").rsplit(":", 1)[0] + ":8091/addon/containers"),
                   e["VDC_USER"], e["VDC_PASS"])

    def login(self):
        data = urllib.parse.urlencode({"username": self.user, "password": self.password}).encode()
        with urllib.request.urlopen(self.api + "/auth/token", data, timeout=20) as r:
            self.token = json.load(r)["access_token"]
        self.token_t = time.time()

    def _call(self, method, url, body=None, ok404=False, timeout=None, retry=True):
        if not self.token or time.time() - self.token_t > 6 * 3600:     # tokens last 8 h
            self.login()
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token,
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            if e.code == 401 and retry:
                self.token = None
                return self._call(method, url, body, ok404, timeout, retry=False)
            if e.code == 404 and ok404:
                return None
            raise VdcError(e.code, detail) from None

    def cloud(self, method, path, body=None, ok404=False):
        return self._call(method, self.api + path, body, ok404)

    def ctr(self, method, path="", body=None, ok404=False, timeout=None):
        return self._call(method, self.ctr_base + path, body, ok404, timeout)

    def wait_job(self, accepted, limit=900, every=3):
        """wait for a container-service job ({"job": id, ...}); returns the job, raises on failure"""
        jid = accepted["job"]
        end = time.time() + limit
        while time.time() < end:
            j = self.ctr("GET", f"/jobs/{jid}")
            if j["state"] == "finished":
                return j
            if j["state"] == "failed":
                raise VdcError(500, f"job {jid} failed: {j.get('error')}")
            time.sleep(every)
        raise VdcError(504, f"job {jid} still running after {limit} s")


# ----------------------------------------------------------------------------- app state
def load_apps(path):
    """apps.json: the desired state, written by paasctl / the deploy owners' CLI"""
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_apps(path, apps):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(apps, f, indent=2, sort_keys=True)
    os.replace(tmp, path)           # atomic: the controller never reads half a file


def replica_index(app, name):
    m = re.fullmatch(re.escape(app) + r"-(\d+)", name)
    return int(m.group(1)) if m else None


def replicas_of(app, containers):
    reps = [c for c in containers if replica_index(app, c["name"]) is not None]
    return sorted(reps, key=lambda c: replica_index(app, c["name"]))


def host_port(c):
    ports = c.get("ports") or []
    return ports[0].get("host_port") if ports else None


def upstream_addr(c):
    """how the router (inside the tenant subnet) reaches a replica: <container host IP>:<host port>"""
    hp = host_port(c)
    return f"{c['address']}:{hp}" if c.get("address") and hp else None


# ----------------------------------------------------------------------------- router config
def render_nginx(upstreams, token):
    """nginx config for one app's router. upstreams: ['10.x.y.z:20001', ...]"""
    lines = ["upstream app_backend {", "    least_conn;"]
    for a in upstreams:
        # passive health check: one failure takes the replica out for 10 s
        lines.append(f"    server {a} max_fails=1 fail_timeout=10s;")
    if not upstreams:
        lines.append("    server 127.0.0.1:8081;      # no replicas yet -> 503")
    lines += ["    keepalive 16;", "}", ""]
    lines.append('server { listen 127.0.0.1:8081; return 503 "no replicas\\n"; }')
    lines.append(f"""
server {{
    listen 80 default_server;

    location = /__router/health {{ access_log off; return 200 "ok\\n"; }}

    # request counter (nginx stub_status) for the autoscaler and the metering owner
    location = /__router/status {{
        access_log off;
        if ($http_x_router_token != "{token}") {{ return 403; }}
        stub_status;
    }}

    location / {{
        proxy_pass http://app_backend;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_connect_timeout 2s;          # a pulled laptop costs at most 2 s, once
        proxy_read_timeout 30s;
        proxy_next_upstream error timeout http_502 http_503 http_504;
        proxy_next_upstream_tries 3;       # retry on another replica
        add_header X-Served-By $upstream_addr always;
    }}
}}""")
    return "\n".join(lines) + "\n"


def conf_hash(conf):
    return hashlib.sha1(conf.encode()).hexdigest()[:12]


def router_command(conf_url, token):
    """the router's own command: start nginx, then every 2 s pull its config from the controller
    and reload when it changed (nginx -t first; a bad config keeps the old one).
    Pull instead of push: the kit's `vdc-host exec` refuses any command of more than one word."""
    loop = (
        "nginx\n"
        "while :; do\n"
        f"  if wget -q -T 3 --header 'X-Router-Token: {token}' -O /tmp/new.conf '{conf_url}' "
        "&& ! cmp -s /tmp/new.conf /etc/nginx/conf.d/default.conf; then\n"
        "    cp /etc/nginx/conf.d/default.conf /tmp/old.conf\n"
        "    cp /tmp/new.conf /etc/nginx/conf.d/default.conf\n"
        "    if nginx -t 2>/dev/null; then nginx -s reload; else cp /tmp/old.conf /etc/nginx/conf.d/default.conf; fi\n"
        "  fi\n"
        "  sleep 2\n"
        "done\n")
    return ["sh", "-c", loop]


def router_requests(base_url, token, timeout=4):
    """total requests the router has served (3rd number of line 3 of stub_status)"""
    req = urllib.request.Request(base_url.rstrip("/") + "/__router/status", headers={"X-Router-Token": token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        lines = r.read().decode().splitlines()
    return int(lines[2].split()[2])
