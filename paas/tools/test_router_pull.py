# self-check (needs docker, run on the runner): the router pulls its config from the controller,
# applies it, follows a change and keeps the old one when a config is bad.
#   python3 tools/test_router_pull.py
import os, subprocess, sys, time, urllib.request
os.environ.update(ROUTER_TOKEN="t0k", CONF_URL="http://172.17.0.1:18080", VDC_USER="x", VDC_PASS="x")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "router"))
import controller as ctl, vdcpaas as vp
confs = {}
ctl.serve_confs(confs)
confs["t-router"] = vp.render_nginx([], "t0k")
cmd = vp.router_command("http://172.17.0.1:18080/t-router.conf", "t0k")
subprocess.run(["docker", "rm", "-f", "t-router"], capture_output=True)
subprocess.run(["docker", "run", "-d", "--name", "t-router", "-p", "18081:80", "nginx:alpine", *cmd], check=True, capture_output=True)
def get(path, hdr=None):
    try:
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18081" + path, headers=hdr or {}), timeout=3) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except Exception as e:
        return 0, str(e)
time.sleep(6)
s = get("/__router/health"); print("health", s); assert s == (200, "ok\n")
s = get("/"); print("no replicas", s); assert s[0] == 503
assert get("/__router/status")[0] == 403 and get("/__router/status", {"X-Router-Token": "t0k"})[0] == 200
confs["t-router"] = vp.render_nginx(["172.17.0.1:18082"], "t0k")          # a change is followed
srv = subprocess.Popen([sys.executable, "-m", "http.server", "18082", "--bind", "0.0.0.0"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(6)
s = get("/"); print("after change", s[0]); assert s[0] == 200
confs["t-router"] = "this is not nginx config;"                         # bad config: old one stays
time.sleep(6)
s = get("/"); print("after bad conf", s[0]); assert s[0] == 200
srv.kill(); subprocess.run(["docker", "rm", "-f", "t-router"], capture_output=True)
print("ALL OK")
