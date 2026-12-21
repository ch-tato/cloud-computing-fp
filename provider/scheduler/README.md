# Scheduler choice: `laptopspread`, mode `active`

## What runs

```
$ sudo ./cluster.sh sched list
mode      active   (cluster.conf SCHED_MODE: off | shadow | active)
default   laptopspread   (SCHED_DEFAULT; 'builtin' = most free RAM)
timeout   5s
plug-ins in /etc/lab/scheduler.d:
  firstfit     /etc/lab/scheduler.d/firstfit.sh
  laptopspread /etc/lab/scheduler.d/laptopspread.sh
  spread       /etc/lab/scheduler.d/spread.sh
```

- **Policy:** [`laptopspread.sh`](laptopspread.sh), our own plug-in, installed with `./cluster.sh sched install ~/laptopspread.sh`.
- **Mode:** `active`. The plug-in's choice is used. In the kit default `shadow` it would only be asked and logged.
- **Fallback:** if the plug-in fails or takes longer than 5 s, the kit's built-in rule (most free RAM) places the guest.
- Settings: `SCHED_MODE=active`, `SCHED_DEFAULT=laptopspread` in `cluster.conf` (see [`../cluster.conf.changes`](../cluster.conf.changes)).

## The rule

The failure domain is the **laptop**, not the spoke. Each laptop carries two spokes (`hvN01`, `hvN02`), and
unplugging it removes both at once. So for each new guest the plug-in:

1. **Filters out** nodes without KVM (the guest would be emulated) and nodes whose PC is overloaded (CPU steal ≥ 30 %).
2. **Scores** each remaining node from 0 to 100 on three parts:

   | Part | Weight | Score |
   |---|---|---|
   | `laptop` | 5 | 100, minus 40 for each guest of the same tenant already on that **laptop** (minus 30 per guest of the same group) |
   | `node` | 2 | 100, minus 30 for each guest of the same tenant on that **spoke** (minus 30 per guest of the same group) |
   | `mem` | 2 | booked RAM left on the spoke after this guest, as a percentage |

3. **Picks** the highest weighted score. Ties go to the node with fewer guests, then to the name.

In short: a tenant's guests go to different laptops first, to different spokes second, and to the emptiest spoke last.

## Why not the other policies

| Policy | What it does | Problem for us |
|---|---|---|
| built-in | most free RAM | ignores the tenant: two replicas of one app can land on the two spokes of the **same** laptop |
| `firstfit` | first node that fits | packs guests together, so one pulled laptop can take a whole app down |
| `spread` | spreads by guest count per node | spreads over spokes, not laptops: `hv201` and `hv202` count as different, but one pull removes both |
| **`laptopspread`** | spreads a tenant over laptops | one pulled laptop takes at most one replica of an app |

This matters for the demo: the lecturer unplugs one spoke laptop, and the SaaS must keep answering.

## Proof that it works

From `./cluster.sh sched log` on 21 Dec (the PaaS tenant asking for container hosts):

```
07:01:50 ctr-paas-2 tenant=paas policy=laptopspread mode=active place=hv201 by=plugin builtin=hv201
07:35:02 ctr-paas-3 tenant=paas policy=laptopspread mode=active place=hv301 by=plugin builtin=hv202
07:36:52 ctr-paas-4 tenant=paas policy=laptopspread mode=active place=hv401 by=plugin builtin=hv202
07:38:02 ctr-paas-5 tenant=paas policy=laptopspread mode=active place=hv501 by=plugin builtin=hv202
```

For hosts 3, 4 and 5 the built-in rule would have chosen `hv202`, the second spoke of laptop 2, which already
held `ctr-paas-2`. `laptopspread` put each one on a different laptop (3, 4, 5) instead.

Screenshots: [`p4-10-sched-list-active.png`](../../evidence/phase-4/p4-10-sched-list-active.png),
[`p4-11-place-explain-laptopspread.png`](../../evidence/phase-4/p4-11-place-explain-laptopspread.png).

## Container-host limit

The container service runs with `--max-hosts 5`: at most 5 container hosts per tenant.

- A spoke has 1977 MB of RAM, 512 MB of it reserved (`GUEST_HOST_RESERVE`), and a `medium` container host
  takes 1024 MB. So **one container host per spoke**.
- 5 hosts = one per laptop plus one on the hub. A PaaS app with 400 MB replicas gets one replica per host,
  plus its router.
- We started with `--max-hosts 2`, which was too few to spread replicas over laptops, and raised it to 5.
- Empty hosts are removed with the [scale-down procedure](../scale-down.md).
