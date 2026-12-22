// Final Project report. Build from the repo root:
//   typst compile --root . report/report.typ report.pdf
// Rule 6: no real campus addresses anywhere in this file.

#set document(title: "Building a Cloud Provider on vdc-cluster", author: "Kelompok 7")
#set page(paper: "a4", margin: (x: 2.2cm, y: 2.2cm), numbering: "1")
#set text(font: "Libertinus Serif", size: 10.5pt, lang: "en")
#set par(justify: true, leading: 0.62em)
#set heading(numbering: "1.")
#show heading.where(level: 1): it => { v(0.6em); it; v(0.25em) }
#show raw: set text(font: "DejaVu Sans Mono", size: 1.08em)
#show table: set text(size: 9pt)
#show table: set par(justify: false)
#set table(stroke: 0.4pt + luma(170), inset: 5pt)
#show figure.caption: set text(size: 9pt)

#let todo(body) = text(fill: rgb("#b00020"))[\[#body\]]
#let ev(name) = raw(name)

// ---------------------------------------------------------------- title
#align(center)[
  #text(size: 17pt, weight: "bold")[Building a Cloud Provider on vdc-cluster]
  #v(0.2em)
  #text(size: 11pt)[Cloud Computing Final Project, Kelompok 7]
  #v(0.2em)
  #text(size: 9.5pt)[Repository: `github.com/ch-tato/cloud-computing-fp` #h(1em) Demo: Batch 2, 22 December 2026]
]

#v(0.4em)
#align(center, table(
  columns: (auto, auto, auto),
  align: left,
  table.header[*Name*][*NRP*][*Part 1 role / Part 2 work*],
  [Muhammad Quthbi Danish Abqori], [5025241036], [Network and access / PaaS router and scaling],
  [Raynald Ramadhani Fachriansyah], [5025240120], [Metering and billing / Metering for PaaS and SaaS],
  [Ayesha Nayla Satrio], [5025231195], [Capacity and placement / SaaS application],
  [Gilbran Mahdavikia Raja], [5025241134], [Service catalog / PaaS deploy API and CLI],
  [Rafi Faheem Aziz], [5025231116], [DC operations / PaaS deploy API and CLI],
))

#v(0.3em)
Campus addresses are written as `<hub>` (the lab PC) and `<campus-pc>` (the PC outside the cluster that runs
our CI runner and the PaaS controller). Evidence files are named `pN-MM-...` and live under `evidence/phase-N/`
in the repository. All times are UTC unless marked WIB.

// ---------------------------------------------------------------- 1
= Architecture

The lab PC is host 1 and carries the hub. Four laptops joined as hosts 2 to 5, two spokes each. They do not
share a switch with the lab PC: every laptop reaches it over WireGuard through the campus network
(`UPLINK_NIC` empty, `WG_ENDPOINT=<hub>`), and the 1600-byte underlay runs inside that tunnel. Figure 1 shows
what ran where on demo morning, after the laptop-pull drills had moved the SaaS router onto the hub.

#let cell(body, fill: white) = box(width: 100%, inset: 4pt, radius: 2pt, fill: fill, stroke: 0.4pt + luma(150), {
  set par(justify: false)
  set text(size: 7.6pt)
  body
})
#let L(body) = align(horizon, text(size: 8pt, weight: "bold", body))
#let c-saas = rgb("#fde7e9")
#let c-paas = rgb("#e6f0fb")
#let c-iaas = rgb("#e8f5e9")
#let c-clu  = rgb("#f3f0e6")

#figure(
  grid(
    columns: (1.1cm, 1fr, 1.4fr, 1fr, 1fr, 1fr, 1fr),
    gutter: 3pt,
    [], align(center, text(size: 8pt, weight: "bold")[`<campus-pc>`\ not in cluster]),
    align(center, text(size: 8pt, weight: "bold")[`<hub>` lab PC\ host 1, never pulled]),
    align(center, text(size: 8pt, weight: "bold")[laptop 2\ hv201, hv202]),
    align(center, text(size: 8pt, weight: "bold")[laptop 3\ hv301, hv302]),
    align(center, text(size: 8pt, weight: "bold")[laptop 4\ hv401, hv402]),
    align(center, text(size: 8pt, weight: "bold")[laptop 5\ hv501, hv502]),

    L[SaaS], cell(fill: c-saas)[browsers of the two customers; `hey` load test],
    cell(fill: c-saas)[`saas-db` (Postgres), `saas-router`, `saas-2` on `ctr-paas-1`; campus port 47100 forwarded here],
    cell(fill: c-saas)[replicas when scaled out], cell(fill: c-saas)[`saas-1` on `ctr-paas-3`],
    cell(fill: c-saas)[replicas when scaled out], cell(fill: c-saas)[replicas when scaled out],

    L[PaaS], cell(fill: c-paas)[`paasctl.py`, `apps.json`, controller (systemd user unit), config server :18080, GitHub runner],
    cell(fill: c-paas)[container host `ctr-paas-1` (on the hub VM)],
    cell(fill: c-paas)[`ctr-paas-N`], cell(fill: c-paas)[`ctr-paas-N`], cell(fill: c-paas)[`ctr-paas-N`], cell(fill: c-paas)[`ctr-paas-N`],

    L[IaaS/ CaaS], cell(fill: c-iaas)[portal and `/docs` in a browser],
    cell(fill: c-iaas)[cloud API :36100, portal :8080, container service :8091, meter loop, scheduler `laptopspread`],
    cell(fill: c-iaas)[tenant VMs, container hosts], cell(fill: c-iaas)[tenant VMs, container hosts],
    cell(fill: c-iaas)[tenant VMs, container hosts], cell(fill: c-iaas)[tenant VMs, container hosts],

    L[Cluster], cell(fill: c-clu)[-],
    cell(fill: c-clu)[hub VM (DHCP, DNS, NAT, Geneve), edge port forwards, WireGuard endpoint UDP 45820],
    cell(fill: c-clu)[2 spokes, 1977 MB each], cell(fill: c-clu)[2 spokes], cell(fill: c-clu)[2 spokes], cell(fill: c-clu)[2 spokes],
  ),
  kind: image,
  caption: [The four layers on the five machines, 22 December. Replica placement changes with load; the hub column does not.],
)

Each layer talks only to the one below it, through an API:

+ A customer of the provider uses the portal or the cloud API (`/docs`) on `<hub>`. The container service is an
  add-on of the same API (`/addon/containers`); it asks the cloud API for `medium` VMs and runs Docker in them.
+ The PaaS is an ordinary tenant (`paas`, user `alice`). Its controller on `<campus-pc>` reads `apps.json` every
  5 s and calls only the cloud API (campus ports) and the container service API. It never runs `docker` or
  `hubctl` on a host (Rule 2). The nginx routers fetch their config from the controller on port 18080.
+ The SaaS is deployed by its GitHub pipeline, which runs `saas/deploy.sh` on the campus runner, which calls
  `paasctl.py`. Nothing in the SaaS knows about the cluster.
+ The meter on the hub reads the cloud API for VM-hours and container-hours, and reaches the router counters
  and the SaaS `/usage` endpoint through ssh to `<campus-pc>`, because the hub cannot reach its own campus port
  forwards.

// ---------------------------------------------------------------- 2
= The five characteristics across the layers

#table(
  columns: (1.6cm, 1fr, 1fr, 1fr),
  align: left,
  table.header[][*IaaS / CaaS provider*][*PaaS*][*SaaS*],
  [*On-demand self-service*],
  [A new customer (`tenant-c`) logged in, started a container, read the bill, all from the customer account
   with no provider help (#ev("p5-01")..#ev("p5-08"), acceptance test #ev("p5-09")).],
  [A sample app is deployed, opened and deleted with `paasctl.py` (#ev("p6-18")..#ev("p6-20")); a teammate
   who did not write the CLI did the same. A git URL deploy builds and pushes the image (#ev("p6-22")).],
  [Customers sign up on the landing page and get their own workspace at once (#ev("p7-01"), #ev("p7-10")).],

  [*Broad network access*],
  [`/docs`, portal and guest SSH from a campus PC, limited to the campus range by `EDGE_ALLOW`
   (#ev("p2-01")..#ev("p2-06")).],
  [One campus URL per app, `http://<hub>:<port>/`, which survives the router being recreated (#ev("p6-08"), #ev("p6-19")).],
  [Two customers used it from two browsers at the same time (#ev("p7-13")).],

  [*Resource pooling*],
  [8 spokes on 4 laptops plus the hub form one pool (#ev("p1-01")); `laptopspread` puts a tenant's next guest on
   the laptop it uses least (#ev("p4-10"), #ev("p4-11")).],
  [Replicas of one app sit on different container hosts and the router balances between them (#ev("p6-07")).],
  [All customers share the same replicas and database; rows are separated by `tenant_id` from the signed
   session (#ev("p7-15"), test `test_tenants_are_isolated`).],

  [*Rapid elasticity*],
  [Container hosts are created when replicas need room and deleted after 120 s empty: 3 → 5 → 3 in the load
   test (#ev("p7-16"), `provider/scale-down.md`, #ev("p4-12")).],
  [Autoscale on requests/s at the router: 1 → 4 → 1 replicas (#ev("p7-16"), `loadtest/scaler.csv`).],
  [The app is stateless, so the PaaS can add replicas without the SaaS changing (#ev("p7-16")).],

  [*Measured service*],
  [VM-hours, container vCPU-hours, disk, internet and tunnel hours, priced on an invoice
   (#ev("p4-06")..#ev("p4-09"), #ev("p5-05"), #ev("p5-06")).],
  [`app-hours` and `app-requests` per app, counted at the router (#ev("p7-03")).],
  [`customer-requests` per customer from `/usage` (#ev("p7-02"), #ev("p7-12"), #ev("p7-14")).],
)

The three metering levels do not add up exactly, and they should not. In #ev("p7-12") the router counted 3864
requests for `saas` while the two customers made 21 and 11. The difference is traffic that belongs to no customer:
the landing and login pages, `/health`, `/usage`, and above all the controller reading the router's status page
every 5 s, which alone is about 720 requests an hour. `provider/meter/reconcile.py` subtracts that known polling
and reports what is left.

The meter has two known gaps. It was stopped by hand on 20 Dec from 15:43 to about 18:20 UTC, so those rounds are
not metered, and the acceptance test ran after the restart. On 21 Dec at about 12:55 UTC a `Ctrl-C` in the wrong tmux pane stopped
the container service for about 15 minutes, and a second meter loop ran for a short time, so a few rounds have
missing or doubled container samples (team log). The reconcile windows start at 14:27 UTC on 21 Dec, after both.

// ---------------------------------------------------------------- 3
= Service catalog and pricing

#table(
  columns: (auto, auto, auto, auto, auto, auto),
  align: (left, center, center, center, right, right),
  table.header[*Type*][*vCPU*][*Memory*][*Disk*][*Per hour*][*Per month (730 h)*],
  [`tiny`], [1], [256 MB], [2 GB], [\$0.005], [\$3.65],
  [`small`], [1], [512 MB], [4 GB], [\$0.01], [\$7.30],
  [`medium`], [2], [1024 MB], [8 GB], [\$0.02], [\$14.60],
)

On top of that: container vCPU \$0.01 per vCPU-hour, disk \$0.10 per GB-month for as long as the VM exists,
tenant internet \$0.002 per hour, a public tunnel \$0.01 per hour. Campus ports, SSH and the web console are free.
One default container running a full month costs \$20.51: the `medium` host \$14.60, its disk \$0.80,
container vCPU \$3.65 and internet \$1.46 (`provider/catalog.md`, #ev("p4-01")).

The price follows memory, because memory is what runs out. A spoke has 1977 MB and keeps about 512 MB for
itself, so one `medium` VM is half of what a spoke can give, and `tiny` to `medium` doubles the price as it
doubles the memory. An empty spoke shows 1465 MB free in `hubctl nodes`, so it fits one `medium` and a little
more; we never had an order refused for lack of vCPU. `medium` is also the largest type we sell: anything
bigger would not fit next to the spoke's own reserve.

We charge for an empty container host on purpose. It still holds 1024 MB on a spoke that nobody else can use.
The acceptance test showed the problem from the customer side: a failed host stayed and was billed until the
customer deleted it by hand (team log, 20 Dec 18:39). The scale-down procedure and the controller's
`REAP_EMPTY_AFTER=120` exist because of that bill.

Quotas: a standard tenant gets 4 VMs, 4 vCPU, 2048 MB and 5 campus ports, enough for two container hosts. The
`paas` tenant gets 8 VMs, 16 vCPU, 8192 MB and 10 ports, because the PaaS needs up to five hosts. We do not
sell floating IPs (the cluster has no pool for them), backups or VM failover, and the catalog says so.

// ---------------------------------------------------------------- 4
= Elasticity

*Rule.* The controller reads the request counter of each app's router every 5 s and smooths the rate
(EWMA, weight 0.5). The target is one replica per 20 req/s, between the app's minimum and maximum
(`paasctl.py autoscale saas 1 4 20` for the test). It scales up as soon as the target is higher, at most once
every 30 s. It scales down one replica at a time, only after the load has been lower for 90 s, and at most once
every 60 s. A replica asks for 400 MB, so each one needs its own container host; a host that stays empty for
120 s is deleted, keeping at least one.

*Test.* `paas/tools/loadtest.sh` ran from `<campus-pc>` against `http://<hub>:47100/` on 21 Dec at 20:36:
60 s idle, 60 s at about 10 req/s, 180 s at about 100 req/s (`hey -c 20 -q 5`), then 300 s of nothing. The
controller's `scaler.csv` is in `evidence/phase-7/loadtest/` with the `hey` output.

#figure(
  image("/evidence/phase-7/p7-16-elasticity-graph.png", width: 88%),
  caption: [Requests/s at the router, replicas, and container hosts of `saas` during the load test (#ev("p7-16")).],
)

What happened, from `scaler.csv` (seconds from the start of the run):

- *160 s:* the heavy phase starts; the smoothed rate is 46 req/s and the controller wants 3 replicas. A fourth
  container host is created at 165 s, a fifth at 205 s.
- *190 s:* desired goes to 4, the maximum, while only 2 replicas answer yet. The third answers at 215 s, the
  fourth at 259 s. From the first decision to four live replicas took about 100 s; most of it is a new host
  booting and installing Docker.
- *about 340 s:* the load stops. The first replica goes at 430 s, then 520 s and 610 s, 90 s apart.
- *560 s and 650 s:* the two hosts left empty are deleted, back to 3.

The heavy phase averaged 93.6 req/s. 13147 responses were 200 and 3708 were 502, 22 % of the total. The light
phase had 600 of 600 at 200. The 502s fall in the minutes when replicas were joining; the dips of the
measured rate to 0 around minute 4 in Figure 2 are the same window. Our reading, which we have not proven, is
that the router started sending traffic to a replica that was listed but not yet listening, and that nginx
reloads under load dropped some connections. The fix we would make first is a health check before a replica
enters the upstream list, plus `proxy_next_upstream error timeout http_502` so a failed request is retried on
another replica.

*What limited us.*
The container service allows 5 hosts per tenant (`--max-hosts 5`, raised from the default 2, #ev("p4-12")).
A `medium` host has 768 MB for containers, so at 400 MB per replica that is one replica per host. The five
hosts are shared by `saas`, `saas-staging`, both routers and the database, which is why the CLI caps an app at
4 replicas. At 100 req/s our rule wanted 5, so the cap was reached. Packing two replicas per host (`--mem 300`) would double that, at the cost of losing
two replicas when one laptop goes.
The second limit is time: a new host takes about a minute before it can run anything.
The third is the hub. Every request enters through the hub's port forward and crosses the WireGuard tunnel
to a laptop and back. We did not saturate it at 100 req/s, but it is a single path for all traffic.

// ---------------------------------------------------------------- 5
= The laptop pull

We rehearsed it twice on 21 Dec (WIB morning of the 22nd), with the SaaS on two replicas and autoscale off so
the result is easy to read. A loop on `<campus-pc>` requested `http://<hub>:47100/health` once a second with a
2 s timeout and logged the status code. At the start, `saas-router` was on laptop 2, `saas-1` on laptop 4,
`saas-2` and `saas-db` on the hub.

*Drill (a): the laptop with a replica (laptop 4), 22:17.* We first cut the wrong laptop twice by mistake
(laptop 5, which carried nothing of `saas`); the log shows no effect. Then laptop 4.

- *What broke:* `saas-1` and its host `ctr-paas-4`. The URL kept answering because `saas-2` was alive.
- *How we noticed:* the health log, then `hubctl nodes` showing hv401 and hv402 `NotReady`.
- *Recovery, all by the controller:* at 22:17:58 it logged `LOST HOST ctr-paas-4` (no answer for 30 s),
  deleted the dead containers and the host, and at 22:18:15 created `saas-1` again on `ctr-paas-3` (laptop 3).
- *How long:* no full outage. From 22:17:13 to 22:17:25 every other check failed, because round robin still
  sent half the requests to the dead replica until nginx marked it down. Two more checks failed at 22:18:15
  and 22:18:18 while the new replica was added. 6 of 1540 checks failed in total (#ev("p8-01")..#ev("p8-03")).

*Drill (b): the laptop with the router (laptop 2), 22:30.* This is the worst case for us, because the router
is the only way in.

- *What broke:* `saas-router`, and for the staging app both `saas-staging-router` and `saas-staging-2`.
- *How we noticed:* every check failed from 22:30:35.
- *Recovery, again by the controller:* `LOST HOST ctr-paas-2` at 22:31:09, a new router created at 22:31:19
  on `ctr-paas-1` (the hub), the URL answering at 22:31:27. The campus port is pinned in `apps.json`, so the
  URL did not change. Staging came back at 22:31:32. Its first attempt failed (`creating ctr-paas-4 on hv401
  failed`), because laptop 4 from drill (a) was still rejoining; the controller deleted the failed host and
  tried elsewhere.
- *How long:* 52 s with no answer, no command typed (#ev("p8-04")). 34 s of it was detection, 18 s repair.
  For the first 40 s requests timed out; for the last 10 s they were refused at once, which is the new router
  starting.

*What we would change.*
First, pin the router to the hub's container host. After drill (b) it is there by chance; it should be there
by rule, and then a pulled laptop can only ever cost a replica, as in drill (a).
Second, shorten detection. 34 of the 52 s were spent deciding that a host was gone (`DEAD_AFTER=30` plus the
hub's own polls); the controller could treat a router that stops answering its status page as lost sooner
than a replica.
Third, stop the half-failed window in drill (a) with `max_fails=1` and `proxy_next_upstream`, the same fix as
for the 502s in the load test.

// ---------------------------------------------------------------- 6
= Contribution ledger

The `vm-hours` metric was added to `provider/metrics.json` on 21 Dec at 14:27, so the meter has VM-hours from
then until the report was read about 9 hours later. In that window every metered VM belonged to one tenant,
`paas`: its five container hosts, 39.42 VM-hours in total. We mapped each host to a laptop with `hubctl vms`,
the team log and the drills. Host names are reused (`ctr-paas-2` ran on laptop 2 until drill (b) took it away
at 22:31, then came back on laptop 4), so the split is an estimate.

#table(
  columns: (auto, auto, 1fr, auto, auto),
  align: (left, left, left, right, right),
  table.header[*Host*][*PC*][*Metered VMs on it*][*VM-hours hosted*][*Share*],
  [1 (lab PC)], [`pc-hub`], [`ctr-paas-1` (database, `saas-2`, later the router)], [9.08], [23 %],
  [2], [`pc-1`], [`ctr-paas-2` until 22:31], [≈ 8.1], [21 %],
  [3], [`pc-2`], [`ctr-paas-3`], [7.33], [19 %],
  [4], [`pc-3`], [`ctr-paas-4`, `ctr-paas-2` after 22:31], [≈ 8.7], [22 %],
  [5], [`pc-4`], [`ctr-paas-5`], [6.17], [16 %],
  table.footer[*Total*][][][*39.42*][],
)

The hosting side is close to even. Laptops 2 to 5 each gave between 6.2 and 8.7 VM-hours, which is what
`laptopspread` is for. Laptop 5 gave the least because `ctr-paas-5` is the last host the controller creates
and the first it removes when load drops.

The using side cannot be split per laptop owner, and that is the finding. All 39.42 VM-hours are the `paas`
tenant, and the PaaS is shared work: the deploy CLI (Gilbran, Rafi), the router and scaling (Quthbi), the SaaS
that runs on it (Ayesha) and the metering that reads it (Raynald). Measured by VM-hours, every owner used the
same pool and nobody used a laptop of their own.

So the sharing was fair between laptops 2 to 5 and unfair to the lab PC. Host 1 hosted the most metered hours
and on top of them the hub VM, the cloud API, the portal, the container service and the meter, none of which
appears as a VM-hour. The guests of Phases 1 to 5 (`tenant-a`, `tenant-b`, `tenant-c`) ran before the metric
existed and are missing from this table too.

A fairer scheme would meter the provider's own services as a tenant of their own, so the hub's load shows up
on the ledger, and credit each laptop for its spoke-hours (time online and `Ready`) rather than only for the
guests that happened to land on it.

// ---------------------------------------------------------------- 7
= Trust model

Joining a laptop needs `vdc-host-bundle.tar`, and that file holds the cluster's join token and the lab SSH key.
Every one of us had it. With it, anyone of us could join another machine to the cluster or log in to the hub VM
and the spokes as the lab user. Root on a laptop also owns that laptop's spokes and the bridge they sit on. The
Geneve overlay is not encrypted, so the owner of laptop 3 can capture the tenant traffic of every guest on
hv301 and hv302, including the SaaS database connection when a replica runs there. WireGuard only protects
the trip between PCs, and it ends on the laptop.

In our cluster that is acceptable because the five of us are the provider. A real provider does not let the
people who own the hardware be tenants on it with root, and does not hand one long-lived secret to every
machine. It would give each host its own credential that can be revoked when the host leaves, encrypt tenant
traffic on the underlay, keep hypervisor access to a small group with logging, and give the CI runner
short-lived tokens instead of the files in `~/paas.env` and `~/.meter-pass`. For us, the cheap step is the last
one plus rotating the bundle after the course.

// ---------------------------------------------------------------- 8
= Single points of failure

The task names three: the hub, the hub host, and the switch. We have no switch; its role is played by the
campus network and the WireGuard endpoint on the lab PC, and losing either cuts every laptop off. The hub VM
and the hub host fail together in practice, since the hub VM runs on the lab PC. Two more appeared during the
project: `<campus-pc>`, which runs the controller and the runner, and the single `saas-db` container with no
replica and no backup.

We would fix the hub host first, because it is all of them at once: control plane, edge, tunnel endpoint,
database and now the router. The kit does not support a second hub, so the realistic first step is recovery
rather than redundancy: a scheduled `pg_dump` of `saas-db` and a copy of the cloud API state to `<campus-pc>`,
plus the rebuild steps written down and timed. The 15 minutes in which a stray `Ctrl-C` stopped the container
service on 21 Dec (runbook, section 5) showed how much depends on one tmux session on that PC.

// ---------------------------------------------------------------- 9
= Individual sections

== Muhammad Quthbi Danish Abqori: network and access, PaaS router and scaling

*Part 1.* My role was broad network access: everything a campus PC uses to reach the cloud. I led Phase 2:
installed and started the cloud API and the portal and set the provider password, then brought the edge up. I
set `EDGE_ALLOW` to the campus `/18`, so the edge ports answer only campus addresses, and
`GUEST_SSH_PASSWORD=no`, so guest SSH works with keys only. The evidence for D1 (`/docs`, the portal and SSH to a
guest from `<campus-pc>`, #ev("p2-01")..#ev("p2-06")) and the host-ID and address plan in `provider/network.md`
are mine. The laptops joined over WireGuard instead of a switch; I wrote down how that is configured
(`UPLINK_NIC` empty, `WG_ENDPOINT=<hub>`) so the next person can add a laptop without guessing.

*Part 2.* I wrote the controller and the router: `controller.py`, `vdcpaas.py` and the starter CLI that the
deploy owners built on. The controller reconciles `apps.json` with the container service every 5 s, recreates
replicas from lost hosts, keeps one campus port per app and autoscales on the router's request rate. The
first design pushed nginx config into the router with the container service's `exec`. That failed: the kit's
`vdc-host exec` accepts one-word commands only. So the routers now pull their config from the controller every
2 s and reload only when it changes.
Before the demo I ran the checks that prove this part: the load test and its graph (D4), with empty
hosts deleted after 120 s (`REAP_EMPTY_AFTER`) so the host count also comes down; both laptop-pull drills
(D5); and the two-customer isolation test of the SaaS. I also made the infra pipeline post its plan on pull
requests (#ev("p7-17")) and kept the team log.

*What went wrong.* Short links lost their port: a link made on `<hub>:47100` redirected to `<hub>/name`.
nginx's `$host` drops the port, and `$http_host` keeps it; one word in `vdcpaas.py`, found only when two real
customers used the app. The load test returned 22 % 502s while replicas joined, which I explain but did not
fix before the demo. In drill (b) the URL was down for 52 s because the router sat on a laptop, which I had
not planned against.

*What I learned.* Spreading replicas is not the same as surviving a pulled laptop. I spread the replicas
over four laptops and still lost the URL for 52 s, because the one router sat on one of them. The parts of an
app that exist once need a place that never leaves, and for us that is the hub. The drill also showed me where
the time goes. 34 of the 52 s were the controller deciding a host was gone, and only 18 s were spent fixing it.
A bug can also hide until real users arrive. The short-link port bug passed every test I had and only showed
up when two customers clicked their own links.

Beyond my own part, building every layer on top of the one below through its API taught me how much a cloud
is a chain of contracts. When the kit's `exec` refused a two-word command, I could not reach around it, so I
changed my design instead. We filled much of the team log afterwards from the hub's
`cluster.log` and our commits, and it still has gaps. Writing each line at the moment would have been cheaper. And working with five people on one
repo made me use branches, pull requests and pipelines for real, not just because the assignment asked.

== Raynald Ramadhani Fachriansyah: Metering and billing, Metering for PaaS and SaaS
*Part 1.* My role was metering and billing. The kit already has the meter (`vdc_meter.py`) and an invoice page in
the portal, so I did not write a meter. I copied the kit's `metrics.json` to `provider/metrics.json`, so the
provider's prices live in our repo, and set them: disk \$0.10 per GB-month, public tunnel \$0.01 per hour,
tenant internet \$0.002 per hour and container vCPU \$0.01 per vCPU-hour. `accounts` and `traffic` stay off, we do not sell them. The meter runs as a loop on `<hub>` in tmux, one round every 5 minutes into
`state/meter.db`, and the portal reads the same file with `--meter-config`, so the extra metrics show on the
invoice. A `gauge` metric is a level times time (a running VM); an `amount` metric is what was used since the
last round. I proved the chain with the acceptance test: `tenant-c` started a container from the portal
and its vCPU-hours, disk and internet appeared in `--report`, the billing overview and the invoice
(#ev("p4-06")..#ev("p4-09"), #ev("p5-05")..#ev("p5-07")).

*Part 2.* I extended the same meter to the PaaS and the SaaS, on three levels. Level 1 is `vm-hours`, the running
VMs. Level 2 is the PaaS app: `container-hours` per container, `app-hours` per app (`provider/meter/app_hours.py`
groups `saas-1`, `saas-2` and `saas-router` under `saas`) and `app-requests` at the router. Level 3 is the SaaS
customer: `customer-requests`, the only metric that is billed (\$0.00001 per request). The others have price 0,
so nothing is charged twice. The router and Ayesha's `GET /usage` only give running totals, so
`provider/meter/usage_delta.py` keeps the last total and prints the difference. The first run prints 0 so history
is not billed, a total that went down counts as new, and an endpoint that fails is skipped and caught up in the
next round. I wrote the `/usage` contract (`saas/usage-contract.json`) so Ayesha could build to it. `provider/meter/reconcile.py` checks that the levels agree, and 26 unit tests cover the scripts. I also
committed the PaaS files that existed only on `<campus-pc>` (IaC, docs, tests), so the repo matched what ran.
Two customers, `app-test` and `demo`, showed 21 and 11 requests in `/usage` and the same numbers in the meter
report (#ev("p7-02"), #ev("p7-03"), #ev("p7-10")..#ev("p7-12")).

*What went wrong.* The hub cannot reach its own campus port, because the port forward only works for traffic
coming from outside, so the request metrics run on `<campus-pc>` over SSH. Tokens stay in files with mode 600 on
that PC and never in the repo. On 21 Dec I sent `Ctrl-C` to the wrong tmux pane. It held the container service, not
the meter. The service was down for about 15 minutes, a second meter loop started for a short time and a few rounds
have missing or doubled samples (team log). The meter had also been stopped by hand on 20 Dec, so there is a gap
before the acceptance test. The router counted 3864 requests while the customers made 32; the rest is traffic with
no customer, mostly the controller reading the router every 5 s, and `reconcile.py` subtracts that estimate.

*What I learned.* Metering only works if every number has one place it can be read from, and a total is not an
amount: a counter must be turned into a difference, with rules for the first run, resets and failures. Levels that
should agree need a script that checks them, or the gap looks like a bug. I also learned to name the pane in every command and to write the pane layout in the runbook before
anyone types into the wrong one.

== Ayesha Nayla Satrio: Capacity and placement, SaaS application

*Part 1.* My role was capacity and placement. The kit's built-in rule picks the spoke with the most free RAM, but
each laptop carries two spokes, so one pulled laptop removes both. I wrote `laptopspread.sh`, a scheduler plug-in
that spreads a tenant's guests over laptops first and spokes second. It runs in mode `active`, and the built-in
rule is the fallback. For `ctr-paas-3`, `ctr-paas-4` and `ctr-paas-5` the built-in rule would have chosen `hv202`,
next to `ctr-paas-2`. The plug-in used laptops 3, 4 and 5 (#ev("p4-10"), #ev("p4-11")). I raised `--max-hosts` from
2 to 5, one host per spoke (#ev("p4-12")). I also wrote the scale-down procedure and `scale_down.py`, which deletes
container hosts that have been empty for 120 s and keeps one, and the provider runbook.

*Part 2.* I built Linkwize, the multi-tenant link shortener. Every query filters by the tenant in the signed
session, `/health` checks the database, and `/usage` reports requests per customer. The app keeps no state, so
every replica shares one Postgres (`saas-db`) and one `SECRET_KEY`. Ten tests pass, including one for tenant
isolation. `deploy.sh` deploys through `paasctl` only. `smoke.sh` retries `/health` for up to 2 minutes, because a
new replica needs a few seconds before it answers.

*What went wrong.* An `exec` into the database container failed with `vdc-host: 3`. The cause is `need()` in the
kit's `vdc-host`, which makes any command with more than one word fail. Rule 1 says to keep the kit as it is, so I
wrote down the one-line fix and left it. Because of it I could not create a second database, so staging uses the
default `postgres` database and production uses `saas_prod`.

*What I learned.* Spreading by laptop instead of by spoke decides whether a pulled laptop takes one replica or the
whole app. A stateless app can be scaled and moved freely, but its state ends up in `saas-db`, a single container
with no backup. That is the part I did not make safe.

== Gilbran Mahdavikia Raja: Service catalog, PaaS deploy API and CLI

*Part 1.* My role was the service catalog, and I led Phase 3. I added the Alpine image that VMs and container
hosts boot from, the machine types `tiny`, `small` and `medium` with their prices, and the default quota of 4 VMs,
4 vCPU and 2048 MB per tenant. I started the container service with `medium` Alpine hosts and tried it as a
customer: tenant `tenant-b` ran `nginx:alpine` from the portal and reached it on a campus port
(#ev("p3-01")..#ev("p3-05")). The portal reads the meter's `metrics.json`, so its billing pages show the extra
metrics next to VM-hours. I later put the portal, the container service and the meter in one tmux session, with a
script that starts them again after `<hub>` reboots. `provider/catalog.md` is mine.

*Part 2.* Rafi and I shared the PaaS deploy work; my half was the CLI and the IaC. I created the `paas` tenant,
with its own admin and a separate account for the pipeline, and set up `<campus-pc>` to run them: Ansible in a
venv, Docker without sudo, and a `paas.env` only its user can read. In `paasctl.py` I added input checks (14 kinds
of bad input are refused), made `wait` check the replica count and the env as well as the image, and added deploy
from a git URL: the CLI clones the repository, builds the image, pushes it to GHCR and deploys it
(#ev("p6-22")). Every command was tried on the real cluster (#ev("p6-09")..#ev("p6-13")). A teammate who had not
written the CLI deployed a sample app with it; no one took screenshots then, so #ev("p6-18")..#ev("p6-20") are
my rerun of the same steps. The IaC is `tenant.yaml`, `apps.yml`, `site.yml` and `up.sh`: `vdc.py apply` for the
tenant, then Ansible for the controller. From an emptied tenant `up.sh` rebuilt the PaaS, and a second run gave
`changed=0` and `no changes` (#ev("p6-14")..#ev("p6-17")). Most of this reached git from `<campus-pc>`, whose
git identity is a teammate's (`ae99ad1`).

*What went wrong.* The first app never got its router config. The controller pushed it with the container
service's `exec`, and the kit's `vdc-host` refuses any command longer than one word (`vdc-host: 3`). I confirmed
that by changing the kit for one test and then restored it, because Rule 1 keeps the kit as it is. The fix went
into our code: the controller serves each router's config over HTTP behind a token, and the router fetches it every
2 s and reloads only after `nginx -t` passes. Next, `up.sh` stopped at a sudo prompt, because the controller was a
system service, and a CI runner cannot type a password. The controller is now a systemd user unit, and `up.sh`
needs no sudo (#ev("p6-21")). In Part 1 the first catalog had a `large` type with 2048 MB. No spoke can hold it,
so every order for it would have failed, and I deleted it. My own first container failed with only
`Run 'docker run --help'`: I had typed `nginx:alphine`, and the real error never reached the portal.

*What I learned.* A catalog is a promise about hardware. A type or a quota the spokes cannot hold looks fine in the
portal and fails only when a customer orders it, so the sizes have to come from the spoke. A quota is permission;
the spoke is the capacity. In the PaaS, the CLI only writes down what the user wants and the controller makes it
true, so a command that returns early, as `wait` did, misleads the pipeline that trusts it. IaC is proven only by
running it twice: a second run that changes nothing shows that the files describe the state, not a list of steps.
And when the kit's API refused something, the change had to happen in my layer, not in the one below.

== Rafi Faheem Aziz: DC operations, PaaS deploy API and CLI

*Part 1.* I was in charge of DC operations. I set up `<hub>` as host 1, the fixed main PC (Rule 5), with
`host init 1`, `init`, `build` and `up`. The laptops join over WireGuard through the campus network, not over a
shared switch, so I exported one join bundle per laptop with `host export --remote` and joined the four laptops
as two spokes each (hv201 to hv502). I turned on `autostart` so the hub and the edge come back
after a reboot, and put the first test guests on the spokes to close Phase 1.

*Part 2.* I built the CI/CD half of the PaaS deploy CLI: a self-hosted GitHub Actions runner on `<campus-pc>`
(outside the cluster, label `vdc`), images in GHCR tagged `saas:<sha7>`, and two pipelines. They call only
`paasctl deploy` and `paasctl wait`, never `docker` or `hubctl` (Rule 2).
The SaaS pipeline runs the tests, builds the image, deploys to staging and smoke-tests it, then updates
production one replica at a time. If the production smoke test fails, it deploys the previous tag again. The
infra pipeline runs check, plan and apply, then a second run that must change nothing.
The repo and its logs are public, so addresses and credentials live in repository secrets, and the pipeline
logs in with its own tenant account. Only pushes by collaborators reach the runner. A pull request gets a
GitHub-hosted check job with no secrets.
For D4 I broke a test on purpose, and the pipeline stopped at the test job (#ev("p7-05")). The fix then
reached production (#ev("p7-06")). The infra pipeline's plan, apply and unchanged second run are in
#ev("p7-07")..#ev("p7-09"). A one-line change reaches production in about two minutes.

*What went wrong.* The run for the fix stopped at staging after 600 s. Container host `ctr-paas-3` kept
failing with "dockerd did not start": the cgroups service was not running on the Alpine host image. The failed
hosts used up the tenant's `--max-hosts 5`, so the rolling update had no room for its extra replica. I scaled
`saas-staging` down to one replica to free space, changed the host script on `<hub>` to start cgroups before
docker, deleted the failed host, created it again and re-ran the failed jobs. The change is one line and exists
only on `<hub>`. I did not commit it into the kit.

*What I learned.* The pipeline reported a timeout in staging, but the cause was two layers down, in container
hosts that could not start docker. A rolling update needs one free replica slot, so a tenant at its host limit
cannot deploy even a healthy image. The fix also touched a script in the kit, and Rule 1 says to use the kit
as it is. I kept the kit unchanged in git and wrote the change down instead of committing it.

// ---------------------------------------------------------------- appendix
#pagebreak()
#set heading(numbering: none)
= Appendix: team log

Copied from `provider/team-log.md` when this PDF was built. Times are UTC.

#{
  let rows = read("/provider/team-log.md").split("\n")
    .filter(l => l.starts-with("| 20"))
    // zero-width space after ".." so ranges like <laptop-2>..<laptop-5> can wrap instead of spilling into the next column
    .map(l => l.trim("|").split(" | ").map(c => c.trim().replace("`", "").replace("..", "..\u{200B}")))
  set text(size: 7.4pt)
  table(
    columns: (1.7cm, 2.3cm, 2cm, 1.12fr, 1fr),
    inset: 3pt,
    table.header[*Date*][*Who*][*Host*][*Command / action*][*Why*],
    ..rows.filter(r => r.len() == 5).flatten().map(c => text(c)),
  )
}
