# PaaS on vdc-cluster

Give it an app name and an image (or a git URL with a Dockerfile); it runs the app as replicas behind an
nginx router with **one campus URL**, `http://10.28.78.113:<campus port>/`, scales it, rolls out new
versions one replica at a time and recreates what a pulled laptop took away.

It is a normal tenant of our cloud (`paas`, user `alice`) and uses only the cloud API and the container
service API (rule 2). It never calls `docker` or `hubctl` on a host.

```
you ── paasctl.py ──> apps.json ──> controller.py ──> container service API ──> container hosts ctr-paas-N
       (the CLI)      (desired)     (every 5 s)                                  ├─ <app>-router (nginx)
                                                                                 └─ <app>-1, <app>-2, ...
campus ── http://10.28.78.113:<campus port>/ ──> <app>-router ──> replicas (tenant network)
```

| Path | What |
|---|---|
| `router/paasctl.py` | the CLI (deploy owners) |
| `router/controller.py`, `router/vdcpaas.py` | the controller and its API client (router and scaling owner) |
| `tenant.yaml` | the tenant's own resources for `vdc.py` (the runner's SSH key) |
| `apps.yml` | base apps that must always exist |
| `site.yml`, `templates/` | Ansible: the controller as a systemd service on the runner, base apps |
| `up.sh` | builds all of it from an empty tenant; a second run changes nothing |
| `tools/test_paasctl.py`, `tools/test_router_pull.py` | self-checks (input checks; router config pull, needs docker) |
| `tools/fake_vdc.py`, `tools/plot.py`, `tools/loadtest.sh` | a stand-in cloud for trying it offline, the scaling graph, load test |

## Where it runs

On the CI runner, **pc-campus** (`10.28.78.160`, never pulled), in `~/cloud-computing-fp/paas`.

Settings live in `~/paas.env` (mode 600, never in git):

```
VDC_API=http://10.28.78.113:36100
VDC_CONTAINERS=http://10.28.78.113:8091/addon/containers
VDC_USER=alice
VDC_PASS=...
REACH=campus
ROUTER_TOKEN=...                     # random; the metering owner reads the routers' counters with it
PAAS_APPS=/home/pc-campus/cloud-computing-fp/paas/apps.json
CONF_URL=http://10.28.78.160:18080   # routers pull their nginx config from the controller here
```

## Build it (from an empty tenant)

```bash
ssh pc-campus
cd ~/cloud-computing-fp
./paas/up.sh          # no sudo: the controller is a systemd user unit
./paas/up.sh          # again: PLAY RECAP changed=0, vdc.py "no changes"
```

The first app's container hosts take a few minutes (each installs Docker). The controller's log:
`journalctl --user -u paas-controller -f`.

## Use it

Every command runs on pc-campus with the settings loaded:

```bash
ssh pc-campus
cd ~/cloud-computing-fp/paas
set -a; . ~/paas.env; set +a
```

| Command | Does |
|---|---|
| `python3 router/paasctl.py deploy demo nginxdemos/hello:plain-text --campus-port 47104` | new app, URL `http://10.28.78.113:47104/` (2 replicas by default) |
| `python3 router/paasctl.py deploy demo nginxdemos/hello:latest` | new version: rolling update, one replica at a time |
| `python3 router/paasctl.py deploy web https://github.com/<user>/<repo>.git#main --port 8000 --campus-port 47103` | clone the repo, build its Dockerfile, push it to `PAAS_REGISTRY`, deploy it |
| `python3 router/paasctl.py wait demo` | until every replica runs the current image and env (for CI/CD) |
| `python3 router/paasctl.py list` | apps, replicas running, URL |
| `python3 router/paasctl.py status demo` | router and replicas: state, host, address, image |
| `python3 router/paasctl.py scale demo 3` | fixed replica count (1-4), autoscale off |
| `python3 router/paasctl.py autoscale demo 2 4 20` | 2-4 replicas, one per 20 req/s at the router |
| `python3 router/paasctl.py env demo GREETING=halo` | set an env var (`GREETING=` removes it); rolling update |
| `python3 router/paasctl.py logs demo --tail 20` | each replica's last lines |
| `python3 router/paasctl.py delete demo` | removes the app, its containers and its URL |

`deploy` options: `--port` (the app's port in the container, default 80), `--mem` (MB per replica, 64-768,
default 400, i.e. one replica per container host), `--replicas` (1-4), `--campus-port` (47000-47999, required
for a new app).

Bad input is refused before anything changes, e.g. `deploy web nginx:alpine` without a campus port, a port
another app has, `scale demo 9`, `env demo 1BAD=x`. The same `deploy` twice changes nothing.

### Campus ports

| Port | App |
|---|---|
| 47100 | saas |
| 47101 | saas-staging |
| 47103 | git-URL test |
| 47104 | D3 test (a teammate's deploy) |

### Images

Container hosts pull **without a login**, so an image must be public (Docker Hub, or a GHCR package set
to public).

A git-URL deploy pushes to `PAAS_REGISTRY` (default `ghcr.io/ch-tato`), so log in on the runner first:
`docker login ghcr.io -u <github user>`, with a GitHub token (classic) that has `write:packages` as the password.
The SaaS pipeline logs out of `ghcr.io` when it ends, so log in again after a pipeline run. A new package starts
private: make it public after the first push (the CLI says so), then deploy again.

## Limits of this cluster

5 container hosts per tenant (`--max-hosts 5`), a `medium` host has 768 MB for containers: with the default
400 MB per replica that is one replica per host plus a router, so at most 4 replicas per app.

## Notes

- The routers **pull** their config (`CONF_URL/<app>-router.conf`, every 2 s) instead of the controller
  pushing it with the container service's `exec`: the kit's `vdc-host exec` refuses commands of more than
  one word (`vdc-host: 3`). Port 18080 on pc-campus must stay reachable from the container hosts.
- `apps.json`, `scaler.csv` and `.vdc-state.json` are state on the runner, not source (`.gitignore`).
- See `docs/router-interface.md` for who owns what between the PaaS roles.
