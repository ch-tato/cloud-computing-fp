# PaaS interface between the roles

Draft by the PaaS deploy owner (A). Owners of the other parts: confirm or change your rows.

## Who owns what

| Part | Owner | Files |
|---|---|---|
| CLI, IaC, README | PaaS deploy A | `router/paasctl.py`, `tenant.yaml`, `apps.yml`, `site.yml`, `templates/`, `up.sh`, `README.md` |
| Pipelines, registry, secrets | PaaS deploy B | `.github/workflows/*`, repository secrets |
| Controller, router, scaling | PaaS router and scaling | `router/controller.py`, `router/vdcpaas.py`, `tools/plot.py`, `tools/loadtest.sh` |
| SaaS application | SaaS | `saas/` |
| Metering of apps and SaaS customers | Metering | `provider/metrics.json` command metrics |

Change another owner's file only after telling them.

## The contract

1. **`apps.json` is the desired state.** Only `paasctl.py` writes it; `controller.py` makes it true. One file,
   on the runner: `PAAS_APPS=/home/pc-campus/cloud-computing-fp/paas/apps.json` (not in git). One entry per app:
   ```json
   {"saas": {"image": "ghcr.io/ch-tato/saas:3f2a1c9", "port": 8000, "env": {"DB_HOST": "..."},
             "mem_mb": 400, "replicas": 2, "campus_port": 47100,
             "autoscale": {"enabled": true, "min": 2, "max": 4, "target_rps": 20}}}
   ```
2. **The controller** runs on pc-campus as the systemd user service `paas-controller` (made by `site.yml`), with
   `~/paas.env`. Log: `journalctl --user -u paas-controller`.
3. **Router config is pulled**, not pushed: every router fetches `CONF_URL/<app>-router.conf` (served by the
   controller on pc-campus `:18080`, header `X-Router-Token`) and reloads nginx when it changes. Reason: the
   kit's `vdc-host exec` takes one-word commands only.
4. **Campus ports**: 47100 saas, 47101 saas-staging, 47102 hello, 47103 git-URL test, 47104 D3 test.
   The router's port is booked through the cloud API with that number, so the URL survives a recreated router.
5. **Pipelines** (B) run on pc-campus as `paas-ci`, and only call:
   `paasctl.py deploy <app> <image>` then `paasctl.py wait <app>`. **Never `--replicas`** on an existing app:
   it would override the autoscaler. `wait` returns when every replica runs the new image and env.
6. **Images are public** (container hosts pull without a login): GHCR packages set to public.
7. **Request counter**: `http://10.28.78.113:<campus port>/__router/status` with header
   `X-Router-Token: $ROUTER_TOKEN` (nginx stub_status). The controller also writes one CSV row per app per
   tick to `paas/scaler.csv` on pc-campus (`ts, app, rps, rps_smoothed, replicas, live, desired,
   container_hosts, action`): the D4 graph and metering read it.
8. **SaaS health URL**: `/health` answering 200 (smoke test of the pipeline). Its database must be shared by
   all replicas and must not sit on a laptop that can be pulled: SaaS and router owners decide where.
9. **Billed apps**: `saas` per request and app-hour; `saas-staging`, `hello` and test apps are not billed
   (metering owner confirms).

## Limits

5 container hosts for the tenant, 768 MB per host for containers; 400 MB replicas, so at most 4 replicas per
app. Raising them: quota (provider, `PUT /provider/tenants/paas/quota`) and `vdc_containers.py --max-hosts`.
