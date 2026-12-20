# Milestones: Network & Access (Part 1) + PaaS Router & Scaling (Part 2)

> **Owner:** me
> **Part 1 role:** #2 Network and access → proves **Broad network access**
> **Part 2 part:** PaaS router and scaling → **Rapid elasticity** (with role 5) and surviving the laptop pull
> **Demo:** Batch 2, **Tue 22/12/2026 08.00**. Servers must already be running. Each member uploads the report to myITS Classroom.
> **Starting point:** nothing built yet (20/12, evening). About 38 hours left.

Facts below come from the kit at `github.com/rm77/cloud2023` (`vdc-cluster`, `vdc-containers`, `vdc-portal`, `iac-lab`).

---

## 0. How to read this file

- Every task has an ID: `N…` = network/access, `R…` = router/scaling, `X…` = a teammate's task I depend on.
- **Blocked by** = must exist before I can finish. **Blocks** = who waits on me.
- ⭐ = on the critical path to a grade. When short of time, do only those.
- Section 6 is the hour-by-hour plan up to the demo.

---

## 1. The picture in one diagram

```
                 campus network (campus PCs, CI runner, lecturer)
                                   │
              ┌────────────────────▼─────────────────────┐
              │ HUB HOST (main PC, never pulled)          │
              │  campus NIC = the edge (my Part 1):       │
              │   :36100 cloud API + /docs + consoles     │  host services
              │   :8080  portal   :8091 containers        │  (not covered by EDGE_ALLOW)
              │   :45222 jump host  :45300-399 consoles   │  forwarded by `edge`,
              │   :46000-999 guest SSH                    │  only from EDGE_ALLOW
              │   :47000-999 tenant ports (app URLs)      │
              │  hub VM (10.20.0.2) + spokes hv101..      │
              └────────────────────┬─────────────────────┘
                       lab switch  │  (underlay, a separate NIC on every laptop)
          ┌────────────────┬───────┴────────┬────────────────┐
     laptop 2          laptop 3          laptop 4          laptop 5
     hv201,hv202       hv301,hv302       ...               ...   (spokes, pullable)
         │                 │
     container hosts (tenant VMs ctr-paas-N) run the router + replicas (my Part 2)
```

---

## 2. Who owns what (people I depend on)

| ID | Owner | What I need from them |
|---|---|---|
| X0 | **Everyone** | Laptop homework done: Linux, nested KVM `Y`, 8 GB RAM, an Ethernet port/adapter + cable, suspend off, QEMU/packer/socat/iproute2/tcpdump installed, kit cloned |
| X1 | Role 1, DC ops | `cluster.sh host init 1 <NIC>`, `init`, `build`, `up` on the hub host; every laptop joined (`host init N <NIC>`, `net-up`, `mtu-check`, `spoke add`); `hubctl nodes` all Ready |
| X2 | Role 3, Catalog | `cloud install/start`, provider password, portal (`portal.py --public-api http://<lab-pc>:36100 --addon containers=…`), a test tenant |
| X3 | Role 3, Catalog | `vdc_containers.py` running on the main PC; a **PaaS tenant** with a raised quota (see R0) |
| X5 | Role 5, Capacity | `SCHED_MODE=active` with `spread`, `--max-hosts` raised (default 2), the empty-host scale-down procedure |
| X6 | PaaS deploy owners (2) | CLI (`paasctl.py` starter is in my zip), CI runner on a campus PC, IaC, pipelines, public images |
| X7 | SaaS owner | App image (public) listening on one port with a `/health` page; their DB plan |
| X8 | PaaS/SaaS metering | Reads my router request counter / CSV |

---

## 3. Part 1: Network & access

**Done when:** a campus PC outside the cluster opens `/docs` and the portal, logs in as a tenant, makes a VM, SSHes to it (own port **and** jump host), opens its web console, and reaches a container on a `47xxx` port. Something outside `EDGE_ALLOW` is refused.

| ID | Task | Blocked by | Blocks | Done when / evidence |
|---|---|---|---|---|
| ⭐ N1 | **Pick the hub host's campus connection** with role 1. The lab PC (wired to campus) is best. A laptop on campus **Wi-Fi** may be unreachable from other PCs (Wi-Fi client isolation). Test it before building anything | nothing | X1, everything | `curl` from a campus PC to a test server on the hub host works |
| N2 | Campus survey: hub's campus address, demo PC's subnet, CI runner's subnet → choose `EDGE_ALLOW` | N1 | N3 | Note in `provider/network.md` (placeholders in the report) |
| ⭐ N3 | Edit `cluster.conf` **before role 1 builds**: `EDGE_ALLOW=<campus-cidr>[,<other>]`, `GUEST_SSH_PASSWORD=no`, `EDGE_IF` if the default-route NIC isn't the campus one, `FLOATING_POOL` empty (rule 4) | N2 | X1 build | Team-log line |
| ⭐ N4 | After `up`: `sudo ./cluster.sh edge up` + `edge status`; check the host firewall doesn't drop the ports | N3, **X1** | N5, N8 | `edge status` shows campus NIC, `allowed from <campus-cidr>` |
| ⭐ N5 | From a campus PC: `/docs` (`:36100/docs`) and the portal (`:8080`) | N4, **X2** | N6 | Screenshots in `evidence/d1/` |
| ⭐ N6 | Same PC: tenant login, register an SSH key, create a VM, `GET /tenant/access`, `ssh -p 460xx`, `ssh -J t-<tenant>@<lab-pc>:45222`, web console | N5, X1 spokes Ready, X2 test tenant | N7 | `evidence/d1/ssh-from-campus.txt` + console screenshot |
| N6b | Deny test: a source outside `EDGE_ALLOW` can't reach `:460xx` / `:47xxx` | N4 | N7 | `evidence/d1/edge-deny.txt` |
| N6c | Optional hardening: limit `:36100,:8080,:8091` to the campus range too (EDGE_ALLOW doesn't cover them) | N4 | — | iptables rule + team-log line |
| ⭐ N7 | **D1 pack** with role 1: `hubctl nodes` Ready + host-ID/address plan + my campus evidence | N6, X1 | **D1 = 25%** | `evidence/d1/` complete |
| N8 | Container on a campus port works from campus (`expose: ports` → `<lab-pc>:47xxx`) | X3, N4 | N10, R2 | `curl` output |
| N9 | CI runner PC reaches `:36100` and `:8091` and guest SSH ports | N4 | X6 | `curl` output |
| N10 | Phase 5 acceptance test, network part | N8 | D2 | Team log |
| N11 | Docs: `provider/network.md`, runbook part "after a reboot / edge", report row *Broad network access*, trust-model + SPOF notes | N7 | D2, D5 | Committed |

---

## 4. Part 2: PaaS router and scaling

**Design:** every app has `<app>-router` (stock `nginx:alpine`) and replicas `<app>-1..n`, all made through the **container service** with `expose: internal`. The router gets **one campus port booked through the cloud API** (`POST /tenant/ports` with a fixed `campus_port`, e.g. 47100), so the URL survives the router being recreated. My `controller.py` pushes the replica list into nginx with the container service's `exec`. It also reads the request counter, scales, and replaces containers from a lost laptop. The code is written and tested against a fake cluster (`tools/fake_vdc.py`).

| ID | Task | Blocked by | Blocks | Done when / evidence |
|---|---|---|---|---|
| ⭐ R0 | **Capacity ask** to roles 3 + 5: PaaS tenant quota ≥ 8 VMs / 16 vCPU / 8192 MB, `max_ports` 5; `vdc_containers.py --max-hosts 5`; enough spokes (one `medium` host = 1 GB per spoke); ideally a baked `docker-alpine` host image | nothing (just ask) | R2–R8 | Settings in team log |
| ⭐ R1 | **Agree interface** with deploy owners: `apps.json` = desired state, `paasctl.py` starter, controller runs on the CI runner PC, images public | nothing | R2, X6 | `paas/docs/router-interface.md` |
| R1b | Run the controller against `fake_vdc.py` on my laptop (tonight, no cluster needed) | nothing | R2 | It scales, recovers, rolls (already passes) |
| ⭐ R2 | First real app: `paasctl deploy hello nginxdemos/hello:plain-text --campus-port 47100`; controller makes router + 2 replicas; open `http://<lab-pc>:47100/` from campus | X3, N8, R0 | R3–R6, X6 (D3 test) | `evidence/paas/router-balancing.txt` (`X-Served-By` alternates) |
| R3 | **Spread**: replicas `mem_mb 400` → one per `medium` host; hosts on different laptops (role 5's spread policy) | R2, X5 | R5 | `paasctl status` + `hubctl vms` mapping → `evidence/paas/spread.txt` |
| ⭐ R4 | **Autoscale**: measure one replica's capacity, set `target_rps`, `paasctl autoscale saas 2 4 <t>` | R2 | R6 | Replicas follow manual load |
| ⭐ R5 | **Laptop pull rehearsal**: pull a spoke laptop, watch `LOST HOST` → delete → recreate; URL keeps answering or comes back < 5 min | R3 | R7 | Timed notes for report §5 |
| R5b | Router counter handed to metering owner (`/__router/status`, CSV) | R2 | X8 | Message sent |
| ⭐ R6 | **Load test + graph** (D4): `tools/loadtest.sh` from campus PC → `tools/plot.py` | R4, X7 (or `hello` first) | **D4 = 20%** | `evidence/elasticity/scaling.png` with up **and** down |
| R7 | Controller started by the PaaS IaC (systemd unit/tmux on runner); `apps.json` in git; 2nd run `changed=0` | R2, X6 | D3 | `evidence/paas/idempotence.txt` |
| R8 | Demo rehearsal: elasticity (5 min) + laptop pull (5 min) | R5, R6 | D5 | Run once end to end |
| R9 | Report: my individual page, §4 Elasticity (with role 5), my part of §5 laptop pull, PaaS cells of the characteristics table | R6, R8 | D5 | Committed |

---

## 5. Who waits on me

| Who | For | Why it matters |
|---|---|---|
| Role 1 | N1, N3 | Hub host choice and `cluster.conf` must be right **before `build`** |
| Everyone | N4–N7 | D1 = 25%; no campus access = no demo from campus at all |
| Role 3 | N8 | Their Phase 3 "done when" |
| Deploy owners | R1, R2, N9 | Their CLI writes my `apps.json`; their runner must reach the API; D3 test uses my router URL |
| Role 5 | R0, R4 | Hosts only grow if replicas grow |
| Metering owner | R5b | "Requests per PaaS app" |

---

## 6. Plan until the demo (Batch 2, Tue 22/12 08.00)

| When | Team (critical path) | Me |
|---|---|---|
| **Sun 20/12 evening** | Everyone finishes laptop homework (X0). Role 1 picks the hub host with me | N1 test, N2, N3 (`cluster.conf` edits). Unpack my zip; run R1b (fake cluster). Send R0 ask to roles 3 + 5 |
| **Mon 21/12 morning** | Role 1: hub `init/build/up` (~15 min), `host export`, laptops join. Role 3: `cloud install/start`, portal, test tenant | N4 `edge up` → N5 → N6 → N6b → N7 (**D1 done by noon**) |
| **Mon 21/12 midday** | Role 3: container service + PaaS tenant + quota. Role 5: sched mode, max-hosts. Deploy owners: runner PC | N8, N9. R1 agreement. Start controller on runner. R2 with `hello` |
| **Mon 21/12 afternoon** | SaaS owner: image public. Deploy owners: CI/CD | R3, R4, R5 (first laptop pull), R5b |
| **Mon 21/12 evening** | SaaS deployed on PaaS. Acceptance test (N10). Report drafting | R6 load test + graph, R7, R8 rehearsal, R9 report pieces |
| **Tue 22/12 06.30** | Everything powered, plugged in, suspend off | Pre-demo checklist (end of `implementation.md`) |

If you fall behind, drop R7 and N6c first, then R3 (say "spread by hub policy" in the report). Never drop N4–N7 or R2/R5/R6.

---

## 7. Checklist

**Part 1:** [ ] N1 [ ] N2 [ ] N3 [ ] N4 [ ] N5 [ ] N6 [ ] N6b [ ] N6c [ ] N7 [ ] N8 [ ] N9 [ ] N10 [ ] N11
**Part 2:** [ ] R0 [ ] R1 [ ] R1b [ ] R2 [ ] R3 [ ] R4 [ ] R5 [ ] R5b [ ] R6 [ ] R7 [ ] R8 [ ] R9
**Every change:** team-log line `date | who | command | why`. No real IPs in the report or slides.
