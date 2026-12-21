# self-check of paasctl's input checks (no cluster needed): bad input is refused and leaves
# apps.json alone, good input is accepted, and the same deploy twice changes nothing.
#   python3 tools/test_paasctl.py
import json
import os
import subprocess
import sys
import tempfile

CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "router", "paasctl.py")
APPS = os.path.join(tempfile.mkdtemp(), "apps.json")
ENV = dict(os.environ, PAAS_APPS=APPS)


def run(*args):
    p = subprocess.run([sys.executable, CLI, *args], env=ENV, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def apps():
    return open(APPS).read() if os.path.exists(APPS) else ""


ok = [("deploy", "hello", "nginxdemos/hello:plain-text", "--campus-port", "47102"),
      ("scale", "hello", "3"),
      ("autoscale", "hello", "2", "4", "20"),
      ("env", "hello", "GREETING=halo")]
bad = [("deploy", "Hello_App", "nginx:alpine", "--campus-port", "47110"),      # name
       ("deploy", "web-router", "nginx:alpine", "--campus-port", "47110"),     # clashes with container names
       ("deploy", "web", "nginx:alpine"),                                       # new app without a port
       ("deploy", "web", "nginx:alpine", "--campus-port", "8080"),              # outside 47000-47999
       ("deploy", "web", "nginx:alpine", "--campus-port", "47102"),             # taken by hello
       ("deploy", "web", "nginx alpine", "--campus-port", "47110"),             # image with a space
       ("deploy", "web", "nginx:alpine", "--campus-port", "47110", "--replicas", "9"),
       ("deploy", "web", "nginx:alpine", "--campus-port", "47110", "--mem", "4096"),
       ("scale", "hello", "0"),
       ("scale", "hello", "9"),
       ("scale", "nope", "2"),                                                  # unknown app
       ("autoscale", "hello", "3", "2", "20"),                                  # min > max
       ("env", "hello", "1BAD=x"),
       ("env", "hello", "NOEQUALS")]

for a in ok:
    code, out = run(*a)
    assert code == 0, (a, out)
    print("ok     ", " ".join(a), "->", out)

before = apps()
for a in bad:
    code, out = run(*a)
    assert code != 0 and "paasctl" in out or "no app" in out, (a, out)
    assert apps() == before, f"{a} changed apps.json"
    print("refused", " ".join(a), "->", out)

code, out = run("deploy", "hello", "nginxdemos/hello:plain-text")
assert code == 0 and apps() == before, "the same deploy twice must not change apps.json"
assert json.loads(apps())["hello"]["campus_port"] == 47102
print("ok      deploy twice -> apps.json unchanged")

# a git URL: stub git and docker, so no network and no registry. "docker manifest" is the public check.
BIN = tempfile.mkdtemp()
for name, body in (("git", 'case "$*" in *private*) exit 128;; *rev-parse*) echo abc1234;; esac'),
                   ("docker", 'case "$*" in *manifest*) exit ${NOT_PUBLIC:-0};; build*) eval "$DURING_BUILD";; esac')):
    with open(os.path.join(BIN, name), "w") as f:
        f.write(f"#!/bin/sh\n{body}\n")
    os.chmod(f.name, 0o755)
ENV.update(PATH=BIN + os.pathsep + ENV["PATH"], PAAS_REGISTRY="ghcr.io/team")
URL = "https://github.com/team/web.git"
before = apps()
for env, url, why in (({}, "https://github.com/team/private.git", "git clone failed"),
                      ({"NOT_PUBLIC": "1"}, URL, "not public")):
    ENV.update(env)
    code, out = run("deploy", "web", url, "--campus-port", "47103")
    assert code != 0 and why in out and apps() == before, (url, out)
    print("refused deploy web", url, "->", out.splitlines()[-1])
ENV["NOT_PUBLIC"] = "0"
ENV["DURING_BUILD"] = "sed -i s/halo/changed-by-a-pipeline/ $PAAS_APPS"
code, out = run("deploy", "web", URL + "#main", "--campus-port", "47103")
assert code == 0 and json.loads(apps())["web"]["image"] == "ghcr.io/team/web:abc1234", out
assert json.loads(apps())["hello"]["env"]["GREETING"] == "changed-by-a-pipeline", "a deploy during the build was undone"
print("ok      deploy from a git URL ->", out.splitlines()[-1])
print("ALL OK")
