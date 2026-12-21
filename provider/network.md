# Host-ID and address plan

Addresses on the underlay (`10.20.0.0/16`) and the tenant networks are private to the cluster.
Campus addresses are placeholders (Rule 6): `<hub>` is the lab PC's campus address, `<campus-pc>` the PC outside the cluster.
Source: `./cluster.sh list`, `hubctl nodes`, `edge status` and each PC's `host.conf`, 21 Dec 2026.

## Laptops and spokes

| PC | Owner | Host ID | Role (`host.conf`) | PC on the underlay (`LABPC_IP`) | Spokes (underlay address) | RAM per spoke |
|---|---|---|---|---|---|---|
| `<hub>` (lab PC, `pc-hub`) | TODO | 1 | `main` | 10.20.1.1 | hub VM (10.20.0.2) | 1977 MB |
| `<laptop-2>` (`pc-1`) | TODO | 2 | `worker` | 10.20.2.1 | hv201 (10.20.2.101), hv202 (10.20.2.102) | 1977 MB |
| `<laptop-3>` (`pc-2`) | TODO | 3 | `worker` | 10.20.3.1 | hv301 (10.20.3.101), hv302 (10.20.3.102) | 1977 MB |
| `<laptop-4>` (`pc-3`) | TODO | 4 | `worker` | 10.20.4.1 | hv401 (10.20.4.101), hv402 (10.20.4.102) | 1977 MB |
| `<laptop-5>` (`pc-4`) | TODO | 5 | `worker` | 10.20.5.1 | hv501 (10.20.5.101), hv502 (10.20.5.102) | 1977 MB |
| `<campus-pc>` (`pc-campus`) | TODO | - | not in the cluster | - | - | - |

Naming rule: laptop `N` runs spokes `hvN01` and `hvN02` at `10.20.N.101` and `10.20.N.102`.
Pulling laptop `N` removes both of its spokes at once, which is why the scheduler spreads by laptop (`laptopspread`).

The hub VM also takes tenant guests (`HUB_SCHEDULABLE=yes`, kit default). The lab PC is never pulled (Rule 5).

## What runs where

| PC | Runs |
|---|---|
| `<hub>` | hub VM (DHCP, DNS, NAT, Geneve tunnels), cloud API, portal, container service, meter loop, edge (campus port forwards) |
| `<laptop-2>`..`<laptop-5>` | spokes only: tenant VMs and container hosts (`ctr-paas-N`, `ctr-<tenant>-N`) |
| `<campus-pc>` | GitHub Actions runner (label `vdc`), PaaS controller (`paas-controller`, systemd user unit), demo browser, load test |

## How the laptops connect

The laptops do not share a switch. Each worker reaches the lab PC over the campus network through a WireGuard tunnel:

| Setting | `<hub>` | Worker laptops |
|---|---|---|
| `UPLINK_NIC` (`host.conf`) | empty | empty: no NIC is bridged to the underlay |
| `WG_ENDPOINT` (`host.conf`) | empty (it is the endpoint) | `<hub>`: the lab PC's campus address |
| WireGuard port | UDP `45820` on `<hub>` (`WG_PORT`, kit default) | - |
| Tunnel addresses | `10.19.0.1` | `10.19.0.<host ID>` (`WG_NET`, kit default) |

`./cluster.sh list` on the hub shows this as `uplink none, WireGuard for PC(s) 2 3 4 5`.

## Networks

| Network | Range | MTU | Notes |
|---|---|---|---|
| Underlay | 10.20.0.0/16 | 1600 (`UNDERLAY_MTU`, kit default) | carried inside WireGuard between the PCs |
| WireGuard | 10.19.0.0/24 | - | one address per PC |
| Tenant overlays (Geneve) | one /24 per tenant, e.g. `paas` 10.100.20.0/24 | 1500 (`TENANT_MTU`, kit default) | VNI 100-254 |
| Campus | `<campus-range>/18` | - | the only range allowed by `EDGE_ALLOW` |

## Campus ports on `<hub>`

Reachable only from `<campus-range>/18` (`EDGE_ALLOW`).

| Port | What |
|---|---|
| 36100 | cloud API (`/docs`) |
| 8080 | portal |
| 45022 | hub SSH (staff only) |
| 45222 | jump host: `ssh -J t-<tenant>@<hub>:45222 <user>@<guest>` |
| 45300-45399 | web consoles |
| 46000-46999 | guest SSH, one port per VM (`ctr-paas-1` = 46000, ...) |
| 47000-47999 | tenant ports: 47100 `saas`, 47101 `saas-staging` |

On `<campus-pc>`: port 18080, where the PaaS routers pull their nginx config from the controller.
