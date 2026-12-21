#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def call(method, url, token=None, form=None, timeout=30):
    data = urllib.parse.urlencode(form).encode() if form else None
    req = urllib.request.Request(url, data=data, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode()
            return r.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, {"detail": body}


def login(api, user, password):
    code, obj = call("POST", api.rstrip("/") + "/auth/token",
                     form={"username": user, "password": password})
    if code != 200 or "access_token" not in obj:
        sys.exit(f"login failed ({code}): {obj.get('detail', obj)}")
    return obj["access_token"]


def load_state(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def host_num(name):
    tail = name.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def plan(hosts, state, now, keep, grace):
    new_state, out = {}, []
    empty = [h for h in hosts
             if h["status"] in ("ready", "error") and not h["containers"] and not h["stacks"]]
    for h in empty:
        new_state[h["name"]] = state.get(h["name"], now)
    ready = [h for h in hosts if h["status"] == "ready"]
    spare = len(ready) - keep
    for h in sorted(hosts, key=lambda x: -host_num(x["name"])):
        n = h["name"]
        if h["status"] == "deleting":
            out.append((n, "SKIP", "already being deleted"))
        elif h["status"] not in ("ready", "error"):
            out.append((n, "SKIP", f"status {h['status']}"))
        elif h["containers"] or h["stacks"]:
            what = ", ".join(h["containers"] + h["stacks"])
            out.append((n, "KEEP", f"runs {what}"))
        else:
            age = now - new_state[n]
            if age < grace:
                out.append((n, "WAIT", f"empty for {int(age)}s, need {grace}s"))
            elif h["status"] == "ready" and spare <= 0:
                out.append((n, "KEEP", f"empty, but --keep {keep} ready host(s) stay"))
            else:
                if h["status"] == "ready":
                    spare -= 1
                out.append((n, "DELETE", "empty" if h["status"] == "ready" else "setup failed, empty"))
    return out, new_state


def wait_job(base, token, job_id, limit=600):
    end = time.time() + limit
    while time.time() < end:
        code, j = call("GET", f"{base}/jobs/{job_id}", token)
        if code == 200 and j.get("state") in ("finished", "failed"):
            return j
        time.sleep(5)
    return {"state": "timeout"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=os.environ.get("VDC_API", "http://127.0.0.1:36100"))
    ap.add_argument("--containers", default=os.environ.get("VDC_CONTAINERS", "http://127.0.0.1:8091/addon/containers"))
    ap.add_argument("--user", default=os.environ.get("VDC_USER"))
    ap.add_argument("--password-file")
    ap.add_argument("--tenant", help="provider login only: the tenant to look at")
    ap.add_argument("--keep", type=int, default=1, help="ready hosts that always stay (default 1)")
    ap.add_argument("--grace", type=int, default=120, help="seconds a host must stay empty (default 120)")
    ap.add_argument("--state", default=os.path.expanduser("~/.scale-down-state.json"))
    ap.add_argument("--apply", action="store_true", help="really delete (default: report only)")
    a = ap.parse_args()

    password = os.environ.get("VDC_PASS")
    if a.password_file:
        with open(os.path.expanduser(a.password_file)) as f:
            password = f.read().strip()
    if not a.user or not password:
        sys.exit("set VDC_USER and VDC_PASS (or --user and --password-file)")

    base = a.containers.rstrip("/")
    token = login(a.api, a.user, password)
    url = base + "/hosts" + (f"?tenant={urllib.parse.quote(a.tenant)}" if a.tenant else "")
    code, hosts = call("GET", url, token)
    if code != 200:
        sys.exit(f"cannot list hosts ({code}): {hosts.get('detail', hosts)}")

    now = time.time()
    decisions, new_state = plan(hosts, load_state(a.state), now, a.keep, a.grace)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp}  hosts={len(hosts)}  keep={a.keep}  grace={a.grace}s  "
          f"mode={'APPLY' if a.apply else 'dry-run'}")
    for name, action, why in decisions:
        print(f"  {action:<7} {name:<16} {why}")
    if not decisions:
        print("  no container hosts")

    deleted = []
    if a.apply:
        for name, action, _ in decisions:
            if action != "DELETE":
                continue
            code, obj = call("DELETE", f"{base}/hosts/{name}", token)
            if code == 202:
                j = wait_job(base, token, obj["job"])
                print(f"  deleted {name}: job {j.get('state')}"
                      + (f" ({j.get('error')})" if j.get("error") else ""))
                if j.get("state") == "finished":
                    deleted.append(name)
            elif code == 409:
                print(f"  skipped {name}: no longer empty ({obj.get('detail')})")
            else:
                print(f"  FAILED  {name}: {code} {obj.get('detail', obj)}")
    for n in deleted:
        new_state.pop(n, None)
    save_state(a.state, new_state)
    if not a.apply and any(d[1] == "DELETE" for d in decisions):
        print("dry run: nothing deleted. Run again with --apply.")


if __name__ == "__main__":
    main()
