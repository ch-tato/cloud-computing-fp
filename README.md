# cloud-computing-fp

Cloud Computing Final Project 2026: a cloud provider built on `vdc-cluster`.

Five laptops run one cluster. The lab PC is the hub (host 1), and four laptops join it as workers over
WireGuard (hosts 2-5, two spokes each). On top of the cluster:

- **IaaS/CaaS provider**: tenants, VMs and container hosts from the portal and the API, a service catalog with
  prices, a meter and invoices, and a scheduler that spreads guests across laptops.
- **PaaS**: a CLI deploys an app as replicas behind one router URL on the hub, scales it on load and recreates what
  a pulled laptop took away.
- **SaaS**: Linkwize, a multi-tenant link shortener, deployed on our PaaS through its own pipeline.

## Team

| Member | Role |
|---|---|
| Muhammad Quthbi Danish Abqori | Network and access; PaaS router and scaling |
| Raynald Ramadhani Fachriansyah | Metering and billing; Metering for PaaS and SaaS |
| Ayesha Nayla Satrio | Capacity and placement; SaaS application |
| Gilbran Mahdavikia Raja | Service catalog; PaaS deploy API and CLI |
| Rafi Faheem Aziz | DC operations; PaaS deploy API and CLI |

## Repository layout

| Path | What is in it |
|---|---|
| [`provider/`](provider/) | `cluster.conf` changes, network plan, service catalog, meter config, scheduler choice, scale-down, [runbook](provider/runbook.md), [team log](provider/team-log.md) |
| [`paas/`](paas/) | the PaaS: CLI, router and controller, IaC (`tenant.yaml`, `site.yml`), pipeline file, [how to use it](paas/README.md) |
| [`saas/`](saas/) | the Linkwize app, its deploy script for our PaaS, tests, pipeline file, [README](saas/README.md) |
| [`evidence/`](evidence/) | screenshots, command output, load-test data and graphs, one folder per phase |
| `.github/workflows/` | the pipelines GitHub runs: `paas-infra.yml` (plan on pull requests, apply on `main`) and `saas.yml` (test, build, staging, production) |
| `cloud2023/` | copy of the course kit, **not changed** (Rule 1). The hub, the meter and the pipelines run it from here |
| `report.pdf` | the report |

Campus addresses are written as `<hub>` and `<campus-pc>` (Rule 6).
