# Implementation guide: Network & Access + PaaS Router & Scaling

The "how" for every task in `milestone.md` (same IDs). Commands come from the kit at
`github.com/rm77/cloud2023`. All `cluster.sh` commands run **on the hub host, in `vdc-cluster/`, with sudo**.

The Part 2 code is in **`paas-router.zip`** (unzip into your repo's `paas/`):

| File | What it is |
|---|---|
| `router/controller.py` | my controller: router config, autoscaling, lost-host recovery, rolling updates, CSV |
| `router/vdcpaas.py` | shared client for the cloud API + container service, nginx config template |
| `router/paasctl.py` | **starter** CLI for the deploy owners (deploy/scale/autoscale/env/list/status/logs/delete/wait) |
| `tools/fake_vdc.py` | a fake cloud API + container service, to run everything on your laptop tonight |
| `tools/loadtest.sh`, `tools/plot.py` | load test and the D4 graph |

Placeholders (rule 6: never real IPs in the report): `<lab-pc>` = hub host's campus address,
`<campus-cidr>` = allowed campus range, `<campus-pc>` = a campus PC **outside** the cluster.

---

# Part 1: Network & access

## What you actually control

The hub host has two kinds of open ports on its campus address:

| Port | What | Who serves it | Filtered by `EDGE_ALLOW`? |
|---|---|---|---|
| 36100 | cloud API, `/docs`, web consoles (`/console/<id>/`) | process on the hub host (`cloud start`) | **no** |
| 8080 | portal (`portal.py`, default port) | process on the hub host | **no** |
| 8091 | container service (`vdc_containers.py`) | process on the hub host | **no** |
| 45022 | hub VM's SSH (staff) | `edge` forward | yes |
| 45222 | tenant jump host (`ssh -J t-<tenant>@…`) | `edge` forward | yes |
| 45300-45399 | web consoles direct (ttyd) | `edge` forward | yes |
| 46000-46999 | one SSH port per guest | `edge` forward | yes |
| 47000-47999 | tenant-booked ports (container URLs, PaaS app URLs) | `edge` forward | yes |
| UDP 45820 | WireGuard for PCs on another subnet | only if used | — |

Two kit facts that catch everyone out:
- **Port forwards don't work from the hub host itself.** Always test from another PC.
- `EDGE_ALLOW` becomes the `-s` of the iptables PREROUTING rule, so it only guards the **forwarded** ports. The API/portal/container service are host services: guard them separately if you want (N6c).

## N1: Choose the hub host's campus connection ⭐ (tonight, before anything is built)

The PDF allows "the lab PC, or one wired laptop that never leaves". Every laptop needs **two** links:
- the **underlay** (the lab switch): an Ethernet NIC **with no IP address**, the `UPLINK_NIC`;
- **campus**: the NIC with the default route, which is the edge (`EDGE_IF`).

So a laptop hub host needs Ethernet → lab switch, plus campus by Wi-Fi or a USB-Ethernet adapter. **Campus Wi-Fi often blocks client-to-client traffic**, and then no campus PC can reach your edge. Test it now:

```bash
# on the candidate hub host
ip -4 -br addr; ip route | head -3              # which NIC has the default route = campus side
python3 -m http.server 18080                    # temporary test server

# on another campus PC (not in the cluster)
curl -m 5 http://<candidate-campus-address>:18080/    # must print a directory listing
```

If it times out over Wi-Fi, use the **lab PC** (wired to campus) as hub host, or give the laptop a wired campus link. Tell role 1 the result. This decides D1.

## N2: Campus survey (15 min)

Write down (private note, not the report): the hub's campus address, the demo PC's subnet, the CI runner PC's subnet. If one subnet covers all of them, that's your `EDGE_ALLOW`. Otherwise list several.

Any laptop that **can't reach the lab switch** joins through WireGuard instead (`host export FILE --remote ID` on the hub host, `host init ID --wg <lab-pc>` on the laptop): see `README-remote-autostart.md`. Then UDP 45820 must be open on the hub host.

## N3: `cluster.conf` edits ⭐ (before role 1 runs `build`)

Settings are baked into the images at build time. Edit `vdc-cluster/cluster.conf` on the hub host:

```bash
EDGE_ALLOW=<campus-cidr>                 # several: 10.a.b.0/24,10.c.0.0/16  (comma, no spaces)
EDGE_IF=                                 # leave empty if the campus NIC has the default route; else e.g. wlp2s0
GUEST_SSH_PASSWORD=no                    # the kit ships 'yes'; guests' SSH ports are open on campus,
                                         # so keys only (the README's own advice)
FLOATING_POOL=                           # empty: rule 4 says no floating IPs
```

Check `ip route`: if `10.20.x.x` is already used on campus, role 1 must change `UNDERLAY_NET`, `HUB_IP` and `LABPC_IP` (README "What you need").

Team-log line: `2026-12-20 | <me> | cluster.conf: EDGE_ALLOW=<campus-cidr>, GUEST_SSH_PASSWORD=no | campus-only access, key-only guests`

## N4: Bring the edge up ⭐

`cluster.sh up` already sets up the forwards. After any change to `EDGE_ALLOW`, rebuild them:

```bash
sudo ./cluster.sh edge up          # clears and rebuilds VDC-EDGE / VDC-EDGE-FWD from cluster.conf
sudo ./cluster.sh edge status      # campus NIC (address)  allowed from <campus-cidr>, every forwarded port
sudo ./cluster.sh edge sync        # only needed after guests were made with hubctl directly
```

Firewall check on the hub host (Docker or ufw can drop forwarded/bridged traffic):

```bash
sudo ufw status 2>/dev/null | head -3
sudo iptables -t nat -S PREROUTING | grep vdc-edge        # the EDGE_ALLOW rule
sudo iptables -S FORWARD | head                           # VDC-EDGE-FWD must be reachable
sudo ss -tlnp | grep -E ':36100|:8080|:8091'              # API, portal, container service listening on 0.0.0.0
```

If ufw is active: `sudo ufw allow from <campus-cidr> to any port 36100,8080,8091 proto tcp` (and the same for 45222, 45300:45399, 46000:46999, 47000:47999 if it blocks forwards).

## N5: `/docs` and the portal from campus ⭐

Blocked by role 3 having done `sudo ./cluster.sh cloud install && sudo ./cluster.sh cloud start` and started the portal. **Ask role 3 to start the portal with `--public-api`**, or web consoles won't open from campus:

```bash
python3 portal.py --api http://127.0.0.1:36100 --public-api http://<lab-pc>:36100 \
                  --addon containers=http://127.0.0.1:8091
```

From `<campus-pc>`:

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://<lab-pc>:36100/docs     # 200
curl -s -o /dev/null -w "%{http_code}\n" http://<lab-pc>:8080/          # 200
```

Open both in a browser; screenshot with the campus PC's `hostname` visible → `evidence/d1/docs-from-campus.png`, `portal-from-campus.png`.

## N6: Tenant VM, own SSH port, jump host, web console ⭐

On `<campus-pc>`, record everything: `script -q ssh-from-campus.txt` (type `exit` at the end).

```bash
API=http://<lab-pc>:36100
TOKEN=$(curl -s -d 'username=<test-user>&password=<pass>' $API/auth/token |
        python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
H=(-H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json')

# 1. register my key (goes into new guests + opens the jump host)
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519
curl -s "${H[@]}" -X POST $API/tenant/keys -d "{\"key\": \"$(cat ~/.ssh/id_ed25519.pub)\"}"

# 2. a VM (CirrOS is built in; use an image role 3 added if you prefer)
curl -s "${H[@]}" -X POST $API/tenant/vms -d '{"name":"netcheck1","flavor":"small"}'
sleep 30; curl -s "${H[@]}" $API/tenant/vms/netcheck1          # status, ip, ssh_port

# 3. how to reach it
curl -s "${H[@]}" $API/tenant/access | python3 -m json.tool    # ssh (own port) and ssh_jump per guest

# 4. own port, then jump host (use the exact lines /tenant/access printed)
ssh -p 460xx cirros@<lab-pc> 'hostname; ip -br addr'
ssh -J t-<tenant>@<lab-pc>:45222 cirros@<guest-ip> 'hostname'

# 5. web console: open the returned "url" in the campus PC's browser (works once, 60 min)
curl -s "${H[@]}" -X POST $API/tenant/vms/netcheck1/console
```

The same steps work in `/docs` (Authorize → Try it out). Screenshot the console → `evidence/d1/console-from-campus.png`.

Common errors: `ssh -J` "Permission denied" = key not in `/tenant/keys` or wrong `t-` account. `460xx` times out = check `edge status`, `EDGE_ALLOW`, or a campus firewall. A guest created *before* the key was added doesn't have the key: recreate it.

## N6b: Prove the allowlist works

From a machine outside `<campus-cidr>` (e.g. a laptop on a phone hotspot that can still route to campus), or temporarily:

```bash
# hub host: allow only some other address, rebuild, test from the campus PC, then restore
sudo sed -i 's|^EDGE_ALLOW=.*|EDGE_ALLOW=192.0.2.1/32|' cluster.conf && sudo ./cluster.sh edge up
#   campus PC: ssh -o ConnectTimeout=5 -p 460xx cirros@<lab-pc>   -> times out   (save output)
sudo sed -i 's|^EDGE_ALLOW=.*|EDGE_ALLOW=<campus-cidr>|' cluster.conf && sudo ./cluster.sh edge up
```

Both changes go in the team log. Output → `evidence/d1/edge-deny.txt`.

## N6c (optional): Same rule for the API, portal and container service

```bash
CAMPUS_IF=$(ip -4 route show default | awk '{print $5; exit}')
sudo iptables -I INPUT -i $CAMPUS_IF -p tcp -m multiport --dports 36100,8080,8091 \
     ! -s <campus-cidr> -j DROP -m comment --comment vdc-campus-only
```

Only on the campus NIC, so the hub VM and spokes (on `br-under`) are untouched. It's gone after a reboot; re-add it from the runbook.

## N7: D1 evidence pack ⭐

`evidence/d1/`: `hubctl-nodes.txt` (`sudo ./cluster.sh hubctl nodes`, role 1), host-ID/address plan (role 1), `edge-status.txt` (`edge status`, IPs blurred), `docs-from-campus.png`, `portal-from-campus.png`, `ssh-from-campus.txt`, `console-from-campus.png`, `edge-deny.txt`.

## N8–N10: Container from campus, runner access, acceptance

- **N8** as the test tenant (portal → Containers, or): `curl -s "${H[@]}" -X POST http://<lab-pc>:8091/addon/containers -d '{"name":"web","image":"nginx:alpine","ports":[80],"expose":"ports"}'`. The first container builds a host (a few minutes). Then `GET …/addon/containers/web` → `ports[0].connect` → `curl http://<lab-pc>:47xxx/` from campus.
- **N9** on the CI runner PC: `curl -s -o /dev/null -w "%{http_code}\n" http://<lab-pc>:36100/docs` and `curl -s http://<lab-pc>:8091/addon/containers` (401 without a token = reachable).
- **N10** during Phase 5: hands off; fix and log whatever fails.

## N11: Docs and report pieces

- `provider/network.md`: the port table above, `EDGE_ALLOW` choice and why, hub-host campus link, how to test.
- Runbook part: *after a hub-host reboot:* `sudo ./cluster.sh boot` (or `autostart on`) restores VMs, edge and API; then `edge status`, a campus `curl`, and re-add N6c.
- Report *Broad network access* row: IaaS/CaaS = edge, campus ports, jump host, web consoles (`evidence/d1/*`); PaaS = one campus URL per app via its router (`evidence/paas/*`); SaaS = browser from any campus PC (`evidence/saas/*`).
- Trust model (§7): the underlay carries tenant traffic and the join token unencrypted (README says use a separate switch/VLAN); root on a laptop sees its spokes' tenant traffic; every laptop has the lab SSH key. A real provider would encrypt the overlay, keep tenant hardware away from operator laptops, and have a separate management network.
- SPOF (§8): the edge and the API live on the hub host, and every laptop hangs off one switch.

---

# Part 2: PaaS router and scaling

## How it works (and why each choice)

```
 campus ── http://<lab-pc>:47100/ ── edge (tenant port, booked via cloud API, PINNED number)
                                          │
                       ctr-paas-1  ┌──────▼──────┐   nginx:alpine, config pushed by the controller
                                   │ saas-router │   through POST /addon/containers/saas-router/exec
                                   └──┬───────┬──┘
              tenant subnet (internal)│       │
                 ctr-paas-2 ┌─────────▼┐   ┌──▼───────┐ ctr-paas-3        replicas: expose internal,
                 (laptop 2) │  saas-1  │   │  saas-2  │ (laptop 3)        mem_mb 400 → 1 per host
                            └──────────┘   └──────────┘

 controller.py (CI runner campus PC, never pulled), every 5 s:
   GET /addon/containers?state=true  → who is running / "unknown" (host gone)
   GET /addon/containers/hosts, GET /tenant/ports
   lost host → DELETE its containers → DELETE the host → recreate (router keeps its campus port)
   push upstream list into the router (only when it changes)
   GET <router>/__router/status → req/s → desired replicas → POST/DELETE replicas
   changed image/env → rolling update, one replica at a time
   CSV row per app → D4 graph, metering
```

| Choice | Reason in the kit |
|---|---|
| Stock `nginx:alpine` router, config via **exec** | No image to build or publish; exec is a container-service API call, so rule 2 holds |
| Replicas `expose: internal` | Uses no tenant ports (quota is 5); the router reaches `<host ip>:<host port>` inside the tenant subnet |
| Router port via **cloud API** `POST /tenant/ports` with `campus_port` | The container service always takes the next free port. The cloud API accepts a fixed `campus_port`, so the **URL survives** recreating the router (this answers "can we choose the port?": yes, this way) |
| Replicas `mem_mb: 400` | The container service fills the *fullest* host first (it's a binpacker). A `medium` host has 1024 − 256 = 768 MB for containers, so 400 MB lets only one replica per host = **spread** |
| Lost host = all its containers `unknown` for 30 s | `?state=true` asks each host over SSH; a pulled laptop answers nothing |
| Delete the dead host before creating anything | Otherwise the container service would place the replacement on the dead host (it still says `ready`) |
| Controller on the CI runner PC | Never pulled, reaches `:36100`, `:8091` and the `:47xxx` router URLs from campus |

## R0: Capacity ask (send tonight) ⭐

To roles 3 and 5:

> PaaS tenant quota: `PUT /provider/tenants/<paas-tenant>/quota` with ≥ 8 VMs, 16 vCPU, 8192 MB (default 4/4/2048 = only two hosts).
> `vdc_containers.py --max-hosts 5` (default 2). Each `medium` host needs a spoke with 1 GB free (spokes have 2048 MB, 512 kept), so at least 5 spokes, spread over laptops, some on the hub host itself (`hv101…`, never pulled).
> Container hosts use the kit image `alpine` (the `--host-image` default), so add it first: `sudo ./cluster.sh image add alpine https://dl-cdn.alpinelinux.org/alpine/v3.22/releases/cloud/alpine-3.22.8-x86_64-bios-cloudinit-r0.qcow2 --user alpine --mem 512` (the README's own example). The PaaS tenant's internet must stay on (hosts install Docker and pull images).
> Optional but big: bake a host image (`vdc-containers/image/build.sh … nginx:alpine nginxdemos/hello:plain-text <saas image>`), then `--host-image docker-alpine`. New hosts then start in about a minute instead of installing Docker.
> Role 5: `SCHED_MODE=active` (`sudo ./cluster.sh sched mode active`), `SCHED_DEFAULT=spread`.

## R1: Interface with the deploy owners ⭐

Write `paas/docs/router-interface.md` together:

1. **`apps.json` is the desired state.** The CLI writes it, `controller.py` makes it true. One entry per app:
   ```json
   {
     "saas": {
       "image": "ghcr.io/<team>/saas:3f2a1c9",
       "port": 8000, "env": {"DB_HOST": "..."},
       "mem_mb": 400, "cpus": 0.5,
       "campus_port": 47100,
       "replicas": 2,
       "autoscale": {"enabled": true, "min": 2, "max": 4, "target_rps": 20}
     }
   }
   ```
2. **`paasctl.py` is a starter.** It covers `deploy`, `scale`, `env`, `logs`, `delete`, `list`, plus `autoscale`, `status` and `wait` (for CI). They own it and extend it (git-URL builds, CI/CD, IaC). Because `deploy` only edits `apps.json`, running it twice changes nothing. That helps D3.
3. **Rolling update is built in:** a new image or env makes the controller add one new replica, wait until it runs, take an old one out of nginx, then delete it, and repeat. The pipeline runs `paasctl deploy saas …:<sha>` then `paasctl wait saas`.
4. **Images must be public** (GHCR package visibility → public). The container service has no registry login, so hosts pull anonymously.
5. **The controller and `apps.json` live on the CI runner PC**, in the PaaS repo checkout, so the pipeline and the controller see the same file.
6. The SaaS owner needs a database that all replicas share (one container, `expose: internal`). If its laptop is pulled, data is lost. Raise it with them: put it on a hub-host spoke, or keep it outside the PaaS.

## R1b: Run it tonight with no cluster

```bash
unzip paas-router.zip && cd paas
python3 tools/fake_vdc.py 18900 &
export VDC_API=http://127.0.0.1:18900 VDC_CONTAINERS=http://127.0.0.1:18900/addon/containers \
       VDC_USER=x VDC_PASS=x ROUTER_TOKEN=test REACH=internal INTERVAL=1 DEAD_AFTER=3
python3 router/paasctl.py deploy saas ghcr.io/team/saas:v1 --campus-port 47100
python3 router/paasctl.py autoscale saas 2 4 20
python3 router/controller.py &                    # watch the log
curl -X POST localhost:18900/__load/70            # fake load -> scales to 4
python3 router/paasctl.py status saas
curl -X POST localhost:18900/__kill/ctr-paas-1    # fake laptop pull -> LOST HOST ... recreate
curl -X POST localhost:18900/__load/0             # scales back down
python3 router/paasctl.py deploy saas ghcr.io/team/saas:v2   # rolling update
python3 tools/plot.py scaler.csv saas test.png
```

I ran exactly this: router + 2 replicas, scale 2→4, router host killed → router recreated on another host **with the same port 47100**, scale 4→2, rolling update v1→v2. The generated nginx config passes `nginx -t`.

## R2: First real app ⭐

On the CI runner PC (any campus PC never pulled), logged in as a **PaaS tenant user** (role 3 creates it; ideally a separate account for the pipeline):

```bash
export VDC_API=http://<lab-pc>:36100 VDC_CONTAINERS=http://<lab-pc>:8091/addon/containers
export VDC_USER=<paas-user> VDC_PASS=<paas-pass> ROUTER_TOKEN=$(openssl rand -hex 16) REACH=campus
echo "ROUTER_TOKEN=$ROUTER_TOKEN" >> ~/paas.env         # keep it: metering needs it too

python3 router/paasctl.py deploy hello nginxdemos/hello:plain-text --campus-port 47100 --replicas 2
tmux new -s paas 'python3 router/controller.py 2>&1 | tee -a controller.log'
```

The first containers create hosts, which takes minutes (watch the portal's Container hosts page or `GET …/jobs`). When the log shows `URL: http://<lab-pc>:47100/`, check from a campus PC:

```bash
for i in $(seq 6); do curl -s -D - -o /dev/null http://<lab-pc>:47100/ | grep -i x-served-by; done
```

Different replica addresses = load balancing works → `evidence/paas/router-balancing.txt`. Pick campus ports for every app up front (e.g. 47100 saas, 47101 saas-staging, 47102 hello) and write them in `router-interface.md`.

## R3: Spread across laptops

- `mem_mb: 400` gives one replica per host (the default in the controller). The router (64 MB) shares a host.
- Which laptop each host landed on: `python3 router/paasctl.py status saas` shows the host (`ctr-…-N`), and role 1's `sudo ./cluster.sh hubctl vms` shows each host VM's spoke. `hv3NN` means laptop with host ID 3 → `evidence/paas/spread.txt`.
- If two hosts land on spokes of the **same laptop**, ask role 5. `spread` keeps a tenant's VMs on different *nodes*, but two spokes of one laptop are two nodes. Fix it with fewer spokes per laptop, or a policy of their own (`README-scheduler.md`, "Your own policy").

## R4: Autoscaling ⭐

Measure first, then set the threshold:

```bash
python3 router/paasctl.py scale saas 1
hey -z 30s -c 20 http://<lab-pc>:47100/       # from a campus PC: note Requests/sec
python3 router/paasctl.py autoscale saas 2 4 <about 50-60% of that number>
```

The rule (`controller.py`, `desired()`):
- `rps` = change in the router's request counter divided by the time between samples, smoothed (EWMA 0.5).
- `target = ceil(rps / target_rps)`, clamped to [min, max].
- **Up:** immediately, at most once per `UP_COOLDOWN` (30 s).
- **Down:** one step at a time, only after `DOWN_STABLE` (90 s) of lower load, at most once per `DOWN_COOLDOWN` (60 s).

All of these are env vars, so you can tune them without editing code. Use the same words in report §4.

**Container hosts follow:** more replicas than hosts → the container service adds a host (up to `--max-hosts`). Fewer replicas → empty hosts remain until role 5's scale-down procedure deletes them (`DELETE /addon/containers/hosts/<name>`). If role 5 agrees, the controller can do it: `REAP_EMPTY_AFTER=120 MIN_HOSTS=3`. Keeping one spare host makes scale-up and recovery much faster (no VM boot).

## R5: Laptop pull ⭐

What happens (env `DEAD_AFTER`, default 30 s):
1. The pulled laptop's spokes stop. Requests to its replicas fail once (2 s connect timeout) and nginx skips them (`max_fails=1`, `proxy_next_upstream`). **The app keeps answering if a replica lives on another laptop.**
2. `?state=true` reports `unknown` for its containers. The next config push drops them from nginx.
3. After 30 s the log shows `LOST HOST ctr-…`: its containers are deleted, then the host.
4. Missing replicas are created on surviving hosts, or on a new one. If the router died, it's recreated and re-booked on the **same campus port**, so the URL is unchanged.

Rehearse it. Run a curl loop on a campus PC, pull a spoke laptop, and time each step:

```bash
while true; do curl -s -m 3 -o /dev/null -w "$(date +%T) %{http_code} %{time_total}s\n" http://<lab-pc>:47100/; sleep 0.5; done
```

If the **router** is on the pulled laptop, the URL is down until it's recreated. That's under a minute with a spare host, and several minutes if a new host must boot and install Docker (that's why R0 asks for the baked image and a spare host). Write it up as your single point of failure in report §5/§8.

Runbook fallback, in case the controller is stuck: `paasctl.py status saas`, then `DELETE` the dead containers from the portal, then delete the dead host. The controller recreates the rest.

## R5b: Metering hook

Tell the metering owner: `curl -s -H "X-Router-Token: $ROUTER_TOKEN" http://<lab-pc>:47100/__router/status`. Line 3, number 3 is the total requests since the router started. It resets when the router is recreated, so their metric should sum the deltas. `scaler.csv` also has `rps` per app every 5 s.

## R6: Load test + graph (D4) ⭐

On a campus PC (not the hub host): `sudo apt install hey` (or download the binary), then:

```bash
./tools/loadtest.sh http://<lab-pc>:47100/       # idle 60 s, light 60 s, heavy 180 s, quiet 300 s
# afterwards, where the controller runs:
python3 tools/plot.py scaler.csv saas evidence/elasticity/scaling.png
```

Adjust `-c`/`-q` in `loadtest.sh` so "heavy" is well above `target_rps × min`. Commit `scaler.csv` (as `evidence/elasticity/timeseries.csv`), the PNG and `loadtest-out/`. The graph has three panels: req/s, replicas (desired vs running), container hosts. It must show **up and down** for full D4 marks.

## R7: In the IaC (D3)

With the deploy owners: `apps.json` lives in the PaaS repo. The playbook (or `vdc.py` + script) installs the controller on the runner as a systemd user service or tmux session, with `paas.env` from secrets. A second run must report `changed=0`: the controller is idempotent, since it only acts on differences.

## R8: Demo script (your 10 minutes)

**Elasticity (5 min):** three terminals on the campus PC.
1. `watch -n2 python3 router/paasctl.py status saas`
2. `tail -f controller.log` (SCALE UP / SCALE DOWN / router upstreams lines)
3. `./tools/loadtest.sh http://<lab-pc>:47100/`

Say the rule and threshold, point at each SCALE line, and keep last night's `scaling.png` open as a backup.

**Laptop pull (5 min):** keep the curl loop running. When the lecturer pulls a laptop, narrate: "nginx already skips it, still 200s… controller marks the host lost after 30 s… deleting… recreating… back to N replicas; same URL."

---

## Pre-demo checklist (Tue 22/12, before 08.00)

- [ ] Hub host on, wired, suspend off. `sudo ./cluster.sh list`: all spokes Ready
- [ ] `sudo ./cluster.sh edge status`: campus NIC and `allowed from <campus-cidr>`. A campus PC opens `:36100/docs` and `:8080`
- [ ] Portal started with `--public-api`; a web console opens from campus
- [ ] Container service running; `paasctl.py list` shows every app with its URL
- [ ] Replicas of `saas` on **different laptops**; a spare host if possible
- [ ] Controller running in tmux on the runner; `scaler.csv` growing
- [ ] `hey` on the campus PC; `loadtest.sh` executable; backup graph committed
- [ ] Laptop-pull runbook steps open; curl loop ready
- [ ] Team log up to date; no real IPs in report or slides; report uploaded to myITS Classroom
