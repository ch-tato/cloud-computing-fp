# Service catalog

What a tenant can order from our cloud, how big it is, and what it costs. Order everything yourself in the
portal (`http://<lab-pc>:8080`) or through the cloud API (`http://<lab-pc>:36100/docs`). To sign up, ask the
provider for a tenant: you get a private network, an admin login and the standard quota.

## Virtual machines

| Machine type | vCPU | Memory | Disk | Price per hour | Running all month (730 h) |
|---|---|---|---|---|---|
| `tiny` | 1 | 256 MB | 2 GB | $0.005 | $3.65 |
| `small` | 1 | 512 MB | 4 GB | $0.01 | $7.30 |
| `medium` | 2 | 1024 MB | 8 GB | $0.02 | $14.60 |

| Image | Login | Smallest machine type | Use it for |
|---|---|---|---|
| `cirros` | `cirros` | `tiny` | a quick network or boot test |
| `alpine` | `alpine` | `small` | real workloads, Docker |

A stopped VM costs nothing except its disk.

## Containers

Give an image name and a port; the service creates and manages the Docker hosts in your tenant.

| Item | Value |
|---|---|
| Container size | 0.5 vCPU and 256 MB by default, 768 MB of memory at most |
| Container host | one `medium` VM, 768 MB of it for containers, billed as a VM |
| Hosts per tenant | 5 at most, created when needed |
| Images | public only (Docker Hub, or a public GHCR package) |
| First container | takes a few minutes, because its host is created first |

An empty host stays, and is billed, until you delete it (portal, *Container hosts*).

## Other prices

| Item | Price |
|---|---|
| Container vCPU | $0.01 per vCPU-hour, on top of the host |
| Disk | $0.10 per GB-month, for as long as the VM exists |
| Internet access | $0.002 per hour for the whole tenant |
| Public tunnel (`https://….trycloudflare.com`) | $0.01 per hour |
| Campus ports, SSH access, web console | free |

**Example:** one default container running all month: host $14.60 + its disk $0.80 + container vCPU $3.65 +
internet $1.46 = **$20.51**. Usage is sampled every 5 minutes; see it any time under *Billing*.

## Quotas

| Limit per tenant | Standard | PaaS |
|---|---|---|
| VMs (container hosts count) | 4 | 8 |
| vCPU | 4 | 16 |
| Memory | 2048 MB | 8192 MB |
| Disk | 40 GB | 100 GB |
| Campus ports (47000-47999) | 5 | 10 |
| Public tunnels, closed after 8 hours | 2 | 2 |
| Container hosts that fit | 2 | 5 |

An order over the quota is refused at once. Ask the provider for a larger quota.

## Limits

- **`medium` is the largest type:** a node has 2 GB of memory and keeps 512 MB for itself.
- **No backups and no VM failover.** If the laptop under your VM goes away, the VM is down until it returns.
  Run replicas on more than one container host and keep your own copy of important data.
- **Reachable from the campus network only,** except through a public tunnel.
- **Floating IPs are not offered:** the cluster has no address pool for them.
