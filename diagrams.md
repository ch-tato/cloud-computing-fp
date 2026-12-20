# How everything works: diagrams

All diagrams are Mermaid. They render on GitHub/GitLab, in VS Code (Markdown Preview Mermaid), or at https://mermaid.live.
Addresses are placeholders (`<lab-pc>` = the hub host's campus address).

### How to read these diagrams

There are two kinds of diagram here:

**Flowcharts** (1, 2, 3, 5, 6, 9, 10) show *things and how they connect*.
- A **box** is a machine, service, container or step. The first line is its name; smaller lines underneath are details (port, size, what runs there).
- A **diamond** `{ }` is a question/decision. Follow the arrow whose label matches the answer ("yes"/"no", "fail"/"ok").
- A **rounded pill** `([ ])` is a start or end point (only in diagram 6).
- A **big labelled frame** (subgraph) groups things that live together: one laptop, one network, one tenant subnet.
- **Solid arrow `-->`**: "calls / sends traffic to / leads to". Read it as *A talks to B*. Text on the arrow says how (port, API call, protocol).
- **Plain line `---`**: physically plugged in / on the same network, no direction implied.
- **Dotted line `-.-`**: a side note attached to that box, not traffic.
- **Yellow boxes**: the parts that are my responsibility ("ME").

**Sequence diagrams** (4, 7, 8) show *what happens over time*.
- Each **column** is one actor (a person, PC, or service), named at the top.
- **Read top to bottom**: each horizontal arrow is one message, and the number on it is its order.
- `->>` solid arrow = a request or action. `-->>` dashed arrow = the reply.
- `-x` (arrow ending in a cross) = the message **failed** (timeout, host gone).
- **Note boxes** spanning columns explain what is going on at that moment (timers, decisions), they are not messages.

Tip: if a diagram is too big, paste just its code block into https://mermaid.live to zoom and pan.

---

## 1. The whole system: four layers on five laptops

**Read it:** top frame = campus, middle frame = hub host, bottom = the lab switch and the four pullable laptops. Start at a campus box (user, demo PC, CI runner) and follow the arrows inward to see which port it enters through and which service handles it.

Each layer only calls the API of the layer below it, logged in as a tenant (rule 2).

```mermaid
flowchart TB
    subgraph CAMPUS["Campus network"]
        USER["SaaS customers<br/>(browser)"]
        DEMO["Campus demo PC<br/>(outside the cluster)"]
        RUNNER["CI runner PC<br/>controller.py + apps.json<br/>(never pulled)"]
        GIT["GitHub / GitLab<br/>repo + public image registry"]
    end

    subgraph HUBHOST["HUB HOST: main PC, never pulled"]
        EDGE["Edge (iptables)<br/>forwards 45222, 45300-45399,<br/>46000-46999, 47000-47999<br/>only from EDGE_ALLOW"]
        API["Cloud API :36100<br/>/docs, logins, quotas, ports"]
        PORTAL["Portal :8080"]
        CTRSVC["Container service :8091<br/>vdc_containers.py"]
        METER["vdc_meter.py<br/>billing"]
        HUBVM["Hub VM 10.20.0.2<br/>hubctl, DNS, NAT,<br/>tenant router, jump host"]
        HV1["Spokes hv101, hv102"]
    end

    subgraph SW["Lab switch: underlay 10.20.0.0/16 + Geneve tunnels"]
    end

    subgraph L2["Laptop 2 (pullable)"]
        HV2["Spokes hv201, hv202"]
    end
    subgraph L3["Laptop 3 (pullable)"]
        HV3["Spokes hv301, hv302"]
    end
    subgraph L4["Laptop 4 (pullable)"]
        HV4["Spokes hv401, hv402"]
    end
    subgraph L5["Laptop 5 (pullable)"]
        HV5["Spokes hv501, hv502"]
    end

    USER -->|"http://lab-pc:47100"| EDGE
    DEMO -->|":36100 /docs, :8080 portal"| API
    DEMO --> PORTAL
    RUNNER -->|"tenant token"| API
    RUNNER -->|"tenant token"| CTRSVC
    RUNNER -->|"read router counter :47100"| EDGE
    GIT -->|"push triggers pipeline"| RUNNER

    PORTAL --> API
    PORTAL --> CTRSVC
    CTRSVC -->|"creates container-host VMs<br/>POST /tenant/vms"| API
    CTRSVC -->|"SSH: docker run / exec"| SW
    METER --> API
    API -->|"hubctl"| HUBVM
    EDGE --> HUBVM
    HUBVM --- SW
    HV1 --- SW
    SW --- HV2
    SW --- HV3
    SW --- HV4
    SW --- HV5
```

### What this shows

This is the whole project on one page. We build a small private cloud out of five laptops and then stack services on top of it.

- **The hub host** is the main PC, and it is never unplugged. Everything that has to stay up runs there:
  - the **Cloud API** (`:36100`), where tenants log in, create VMs, book ports and check quotas
  - the **portal** (`:8080`), a web UI over that API
  - the **container service** (`:8091`), which runs Docker containers for tenants
  - the **meter**, which does billing
  - the **Hub VM** (`10.20.0.2`), the cluster's brain: `hubctl`, DNS, NAT, the router between tenant networks, and the SSH jump host
- **The edge** is a set of iptables rules on the hub host. It is the only door from the campus network into the lab. It forwards a few port ranges (jump host, web consoles, guest SSH, app URLs), and only for campus addresses listed in `EDGE_ALLOW`.
- **Spokes** are hypervisors (`hv101`…`hv502`), two on each laptop. Tenant VMs actually run on them. Laptops 2 to 5 are "pullable": the demo can unplug one and the system has to survive.
- **The lab switch** links all the laptops on the underlay network `10.20.0.0/16`. Tenant networks run as Geneve tunnels on top of it, so a tenant's VMs see one private subnet even when they sit on different laptops.
- **Outside the cluster:**
  - customers open apps at `http://lab-pc:47xxx`
  - the demo PC shows the API docs and the portal
  - the **CI runner PC** runs `controller.py`, the PaaS brain. GitHub/GitLab pushes trigger it, and it calls the API and container service with a tenant token, like any customer would.

The key rule ("rule 2") is that each layer is just a **customer of the layer below**. It logs in with a tenant token and uses the public API, and it gets no special back door.

---

## 2. The four layers and who owns what

**Read it:** bottom to top is the stack, from hardware up to the SaaS app. Each arrow says *what API the upper layer uses* to get resources from the one below it.

```mermaid
flowchart TB
    SAAS["SaaS: multi-tenant app<br/>(SaaS owner)"]
    PAAS["PaaS: paasctl CLI, CI/CD (deploy owners)<br/>router + autoscaler + recovery (ME)<br/>app metering (metering owner)"]
    CAAS["CaaS: vdc-containers<br/>containers on container-host VMs (role 3)<br/>host limits, scale-down (role 5)"]
    IAAS["IaaS: vdc-cluster kit<br/>hub + spokes (role 1), edge + access (ME)<br/>catalog, portal (role 3), billing (role 4)"]
    HW["Laptops: hub host + 4 spoke laptops"]

    SAAS -->|"PaaS API: paasctl deploy saas image"| PAAS
    PAAS -->|"container service API + tenant token"| CAAS
    CAAS -->|"cloud API + tenant token"| IAAS
    IAAS -->|"runs on"| HW

    style PAAS fill:#ffe9b3,stroke:#c48a00
    style IAAS fill:#ffe9b3,stroke:#c48a00
```

### What this shows

The cloud is built in four service layers, the same stack as AWS/Heroku-style clouds:

1. **IaaS (Infrastructure as a Service):** you get raw VMs and networks. This is the `vdc-cluster` kit: hub + spokes (role 1), edge + campus access (me), image catalog + portal (role 3), billing (role 4).
2. **CaaS (Containers as a Service):** you ask for a container instead of a VM. The container service decides which VM ("container host") to run it on, and creates new host VMs through the IaaS API when they are full (role 3). Role 5 sets limits on how many hosts can exist and removes empty ones.
3. **PaaS (Platform as a Service):** you just say "run my image as app X" (`paasctl deploy`). The platform takes care of replicas, load balancing, autoscaling and recovery when a laptop dies. That part is mine. The deploy owners do the CLI and CI/CD, and the metering owner counts requests per app.
4. **SaaS (Software as a Service):** the actual end-user application, a multi-tenant web app run on the PaaS.

Each arrow is the only interface a layer may use to talk to the one below it. Yellow layers are the ones where I own a piece.

(Yellow = layers where you own a part.)

---

## 3. Part 1, my role: every way into the cloud from campus

**Read it:** left = a campus PC, middle = the ports exposed on the hub host, right = where each port ends up inside the lab. Ports drawn behind the diamond are filtered by `EDGE_ALLOW`; the three on top are not (see the dotted note).

```mermaid
flowchart LR
    PC["Campus PC"]

    subgraph HOST["Hub host campus address (lab-pc)"]
        direction TB
        CHECK{"Source address<br/>in EDGE_ALLOW?"}
        P36100[":36100 cloud API<br/>/docs, logins,<br/>/console/id/"]
        P8080[":8080 portal"]
        P8091[":8091 container service"]
        P45222[":45222 jump host"]
        P453[":45300-45399<br/>web consoles (ttyd)"]
        P46[":46000-46999<br/>one SSH port per guest"]
        P47[":47000-47999<br/>tenant ports = app URLs"]
        DROP["refused"]
    end

    subgraph INSIDE["Inside the lab"]
        HUB["Hub VM<br/>jump host t-tenant,<br/>ttyd consoles"]
        GUEST["Tenant VM :22"]
        CTR["Container on a host VM<br/>host port 20000-20999"]
    end

    PC --> P36100
    PC --> P8080
    PC --> P8091
    PC --> CHECK
    CHECK -->|"yes"| P45222
    CHECK -->|"yes"| P453
    CHECK -->|"yes"| P46
    CHECK -->|"yes"| P47
    CHECK -->|"no"| DROP

    P45222 --> HUB
    HUB -->|"ssh -J, only into<br/>own tenant subnet"| GUEST
    P453 --> HUB
    P46 --> GUEST
    P47 --> CTR

    NOTE["36100, 8080 and 8091 are host services:<br/>EDGE_ALLOW does NOT guard them.<br/>Optional iptables INPUT rule (N6c)."]
    P8091 -.- NOTE
```

### What this shows

This is my IaaS job: **how someone on campus can reach anything in the cloud**, and what is blocked.

- **Always open (host services):** `:36100` API (including `/docs` and the browser console page), `:8080` portal, `:8091` container service. These run directly on the hub host, so the edge forwarding rules don't apply to them. They are protected by login tokens instead. If we also want to restrict them by IP, there is an optional `INPUT` firewall rule (N6c).
- **Only from `EDGE_ALLOW` addresses** (anyone else is refused). These ports are forwarded (DNAT) into the lab:
  - `:45222`, the **jump host** on the Hub VM. Each tenant gets a user `t-<tenant>` that can only jump into its **own** subnet (`ssh -J`).
  - `:45300-45399`, **web consoles** (ttyd): a terminal for a VM in your browser, no SSH key needed.
  - `:46000-46999`, **one SSH port per VM**. The API assigns a port, and the edge maps it straight to that VM's port 22.
  - `:47000-47999`, **tenant ports**. A tenant books one and points it at a VM or a container port. This is how PaaS apps get public URLs like `lab-pc:47100`.

So there are three ways into a VM (direct port, jump host, web console) and one way into an app (tenant port).

---

## 4. Part 1: the D1 test, step by step

**Read it:** follow the numbers. Steps 1–8 are API calls to create a VM, the rest are the three ways of getting into it (direct SSH port, jump host, browser console). The last note is the negative test.

```mermaid
sequenceDiagram
    autonumber
    actor S as You on a campus PC
    participant E as Edge (hub host)
    participant A as Cloud API :36100
    participant H as Hub VM
    participant V as Tenant VM (on a spoke)

    S->>A: GET /docs and portal :8080 (screenshot)
    S->>A: POST /auth/token (test tenant)
    A-->>S: access_token (8 h)
    S->>A: POST /tenant/keys (my public key)
    S->>A: POST /tenant/vms {"name":"netcheck1","flavor":"small"}
    A->>H: hubctl vm add
    H->>V: boot on a Ready spoke, gets IP + SSH port 460xx
    S->>A: GET /tenant/access
    A-->>S: ssh -p 460xx ... and ssh -J t-tenant@lab-pc:45222 ...
    S->>E: ssh -p 460xx cirros@lab-pc
    E->>V: forwarded to :22 (source in EDGE_ALLOW)
    S->>E: ssh -J t-tenant@lab-pc:45222 cirros@guest-ip
    E->>H: jump host
    H->>V: forwarded into the tenant subnet only
    S->>A: POST /tenant/vms/netcheck1/console
    A-->>S: http://lab-pc:36100/console/id/ (open in browser)
    Note over S,E: Deny test: from outside EDGE_ALLOW, ssh -p 460xx times out
```

### What this shows

This is the **D1 deliverable test**: proof that a normal tenant on campus can use the IaaS end to end.

1. Open the API docs and portal (screenshot as evidence).
2. Log in as the test tenant and get an 8-hour token.
3. Upload an SSH public key.
4. Create a VM `netcheck1`. The API calls `hubctl` on the Hub VM, which boots it on a healthy spoke, gives it an IP and books an SSH port `460xx`.
5. Ask `/tenant/access`, which returns the exact SSH commands to use.
6. Test all three access paths: **direct port** (`ssh -p 460xx`), **jump host** (`ssh -J t-tenant@lab-pc:45222`) and the **web console** URL.
7. **Deny test:** from a machine not in `EDGE_ALLOW`, the same SSH times out, which shows the filter works.

---

## 5. Part 2, my part: what one PaaS app looks like

**Read it:** traffic flows top to bottom: browser → edge port 47100 → router → one of the replicas → database. The boxes on the side (`controller.py`, container service) are the control plane: they do not carry user traffic, they create/delete containers and rewrite the router's config.

```mermaid
flowchart TB
    C["Customer browser on campus"]
    EDGE["Edge on hub host<br/>lab-pc:47100<br/>(booked via cloud API,<br/>pinned campus_port)"]

    subgraph TENANT["PaaS tenant subnet (e.g. 10.101.20.0/24)"]
        subgraph H1["ctr-paas-1 (spoke on laptop 2)"]
            R["saas-router<br/>nginx:alpine, 64 MB<br/>/__router/health<br/>/__router/status (token)"]
        end
        subgraph H2["ctr-paas-2 (spoke on laptop 3)"]
            R1["saas-1<br/>400 MB, expose internal<br/>host-ip:20000"]
        end
        subgraph H3["ctr-paas-3 (spoke on laptop 4)"]
            R2["saas-2<br/>400 MB, expose internal<br/>host-ip:20000"]
        end
        DB["saas-db<br/>(SaaS owner, shared data)"]
    end

    CTL["controller.py<br/>on the CI runner PC"]
    CS["Container service :8091"]

    C --> EDGE --> R
    R -->|"least_conn, skip failed for 10 s,<br/>retry on another replica"| R1
    R --> R2
    R1 --> DB
    R2 --> DB

    CTL -->|"GET ?state=true, POST/DELETE containers,<br/>POST /saas-router/exec (push nginx config)"| CS
    CS -->|"SSH + docker"| H1
    CS --> H2
    CS --> H3
    CTL -->|"GET /__router/status every 5 s"| EDGE

    NOTE["400 MB per replica + 768 MB free per medium host<br/>= one replica per host = spread over laptops"]
    H3 -.- NOTE
```

### What this shows

This is my PaaS piece: **what one deployed app actually is** on the cluster. Example: the app `saas` with 2 replicas.

- The customer hits `lab-pc:47100`. That port is booked through the cloud API and **pinned**, so the URL never changes, even after a failure.
- The edge forwards it to **`saas-router`**, a small nginx container (64 MB). It load-balances with `least_conn` (send to the least busy replica). If a replica fails, nginx retries the request on another one and skips the bad one for 10 s. It also exposes `/__router/health` and a token-protected `/__router/status`, which holds the request counter.
- **`saas-1`, `saas-2`** are the app replicas (400 MB each). They are only reachable inside the tenant subnet (`expose internal`), and they share the database `saas-db`.
- **Why each one is on a different laptop:** a medium host VM has 768 MB free, and a replica needs 400 MB, so only one replica fits per host. Hosts are spread across laptops, so unplugging one laptop kills at most one replica.
- **Control plane:** `controller.py` (on the CI runner) never touches user traffic. Through the container service it reads the real state, creates and deletes containers, and pushes new nginx configs into the router (`exec`). Every 5 s it also reads the router's counter to measure load.

---

## 6. Part 2: one controller tick (every 5 s)

**Read it:** this is one loop iteration. Start at *tick*, answer each diamond, and you always end at *sleep until next tick*. The upper part handles dead hosts, the middle decides how many replicas are wanted, the lower part makes reality match.

```mermaid
flowchart TD
    START(["tick"]) --> READ["Read apps.json (desired state)"]
    READ --> SNAP["GET /addon/containers?state=true<br/>GET /addon/containers/hosts<br/>GET /tenant/ports"]
    SNAP --> LOST{"A host whose containers are all<br/>'unknown' for 30 s?"}
    LOST -->|"yes"| DELC["DELETE its containers<br/>DELETE ports pointing at it"]
    DELC --> DELH["When empty: DELETE the host<br/>(so nothing is placed on it)"]
    DELH --> BLOCK["Block new creations<br/>until the host is gone"]
    LOST -->|"no"| APPS
    BLOCK --> APPS

    APPS["For each app"] --> RPS["Read router counter<br/>rps = delta / time, smoothed"]
    RPS --> AUTO{"Autoscale on?"}
    AUTO -->|"no"| FIXED["desired = replicas"]
    AUTO -->|"yes"| RULE["target = ceil(rps / target_rps), clamped to min..max<br/>up: now (30 s cooldown)<br/>down: -1 after 90 s low (60 s cooldown)"]
    FIXED --> ROUTER
    RULE --> ROUTER

    ROUTER{"Router exists<br/>and running?"}
    ROUTER -->|"missing"| MKR["POST container app-router<br/>(nginx:alpine, internal)"]
    ROUTER -->|"running"| PORT["Campus port booked?<br/>if not: POST /tenant/ports<br/>with the pinned campus_port"]
    PORT --> PUSH{"Upstream list changed?"}
    PUSH -->|"yes"| EXEC["exec: write nginx config,<br/>nginx -t, nginx -s reload"]
    PUSH -->|"no"| CONV
    EXEC --> CONV
    MKR --> CONV

    CONV{"Compare replicas with desired"}
    CONV -->|"too few"| ADD["POST new replica app-k"]
    CONV -->|"too many"| DEL["Take one out of nginx first,<br/>then DELETE it"]
    CONV -->|"image or env changed"| ROLL["Add 1 new replica;<br/>old one is deleted once<br/>the new one runs"]
    CONV -->|"equal"| LOG
    ADD --> LOG
    DEL --> LOG
    ROLL --> LOG
    LOG["Append CSV row:<br/>rps, replicas, live, desired, hosts"] --> END(["sleep until next tick"])
```

### What this shows

This is the **logic of `controller.py`**. It is a *reconcile loop*, like Kubernetes: every 5 s it compares **desired state** (`apps.json`) with **actual state** (from the APIs) and fixes the difference.

1. **Snapshot:** list containers, hosts and booked ports.
2. **Dead-host check:** if every container on a host has reported `unknown` for 30 s, the laptop is probably gone. Delete its containers and ports, then the host itself, so nothing gets scheduled there again. Until the host is gone, don't create new containers.
3. **Work out the desired replica count for each app:**
   - autoscale off: the fixed `replicas` value
   - autoscale on: `ceil(rps / target_rps)`, kept between min and max. Scaling **up** happens right away (30 s cooldown). Scaling **down** happens one step at a time, only after 90 s of low load (60 s cooldown), so it doesn't flap.
4. **Router:** create it if it is missing, make sure its campus port is booked, and rewrite and reload nginx if the replica list changed. The config is checked with `nginx -t` first.
5. **Converge replicas:**
   - too few: add one
   - too many: remove it from nginx **first**, then delete it, so no request hits a dying container
   - image or env changed: rolling update, adding one new replica and deleting one old one once the new one is running
6. **Log** a CSV row (rps, replicas, …). `plot.py` later turns it into the D4 graph.

---

## 7. Part 2: the laptop pull (what the lecturer will see)

**Read it:** step through the numbers. The crossed arrow is the moment the laptop is unplugged; the steps after it show (a) nginx retrying so the user sees no error, then (b) the controller replacing the lost replica on another laptop.

```mermaid
sequenceDiagram
    autonumber
    actor L as Lecturer
    participant U as Curl loop (campus PC)
    participant R as saas-router (laptop 2)
    participant A as saas-1 (laptop 3)
    participant B as saas-2 (laptop 4)
    participant C as controller.py
    participant S as Container service

    U->>R: GET / (every 0.5 s)
    R->>A: proxied
    A-->>U: 200
    L->>B: unplugs laptop 4
    U->>R: GET /
    R-xB: connect timeout (2 s)
    R->>A: proxy_next_upstream: retry
    A-->>U: 200 (one slow request, no error)
    Note over R,B: nginx marks saas-2 failed for 10 s
    C->>S: GET ?state=true
    S-->>C: saas-2 state "unknown"
    C->>R: exec: new config without saas-2
    Note over C: 30 s later: LOST HOST ctr-paas-3
    C->>S: DELETE saas-2
    C->>S: DELETE host ctr-paas-3
    C->>S: POST saas-3 (replacement)
    S-->>C: placed on a host on a surviving laptop
    C->>R: exec: config with saas-1 + saas-3
    U->>R: GET /
    R->>A: 200s continue, 2 replicas again
    Note over U,S: If the ROUTER's laptop is pulled: the router is recreated<br/>and re-booked on the SAME campus port, so the URL comes back.
```

### What this shows

This is **the fault-tolerance demo**: the lecturer unplugs a laptop while traffic is running.

- A curl loop requests the app every 0.5 s.
- Laptop 4 (with `saas-2`) is unplugged. The next request sent to `saas-2` times out after 2 s, and **nginx automatically retries it on `saas-1`**. The user sees one slow response but **no error**.
- The controller sees `saas-2` go `unknown` and removes it from the nginx config right away.
- After 30 s it decides the host is lost: it deletes `saas-2` and host `ctr-paas-3`, and creates a replacement `saas-3`, which lands on a surviving laptop. nginx is updated, and the app is back to 2 replicas.
- If the laptop with the **router** is the one unplugged, there is a short outage. The controller recreates the router and books the **same** campus port again, so the URL comes back without anyone changing anything.

---

## 8. Part 2: scaling under the load test

**Read it:** load comes in at the top, the controller sees the higher request rate and adds replicas (creating a new host VM if no host has room), then when load stops (crossed arrow) it removes them again, one at a time.

```mermaid
sequenceDiagram
    autonumber
    participant H as hey (campus PC)
    participant R as saas-router
    participant C as controller.py
    participant S as Container service
    participant K as Cloud API / hub

    H->>R: ~100 req/s for 180 s
    C->>R: GET /__router/status
    R-->>C: requests counter
    Note over C: rps 100 / target 20 = 5, clamped to max 4
    C->>S: POST saas-3, POST saas-4
    S->>S: no host has 400 MB free
    S->>K: POST /tenant/vms ctr-paas-4 (new host)
    K-->>S: VM on a spoke chosen by the spread policy
    S-->>C: saas-3, saas-4 running
    C->>R: exec: 4 upstreams
    H--xR: load stops
    Note over C: 90 s of low rps: scale down one step per 60 s
    C->>R: exec: drop saas-4 from nginx
    C->>S: DELETE saas-4
    Note over S: empty host remains until role 5's<br/>scale-down procedure (or REAP_EMPTY_AFTER) deletes it
    C->>C: every tick: CSV row, which plot.py turns into the D4 graph
```

### What this shows

This is **autoscaling under load**, the D4 load test.

- `hey` sends about 100 requests/s for 3 minutes.
- The controller reads the router's request counter: 100 rps / target 20 = 5 replicas, capped at max 4. It asks for `saas-3` and `saas-4`.
- No existing host has 400 MB free, so the **container service creates a new host VM** through the cloud API. The spread policy picks a spoke for it. The new replicas start and get added to nginx.
- When the load stops, after 90 s of low traffic the controller scales down one replica per 60 s, removing each from nginx before deleting it.
- The host VM that is left empty is cleaned up later by role 5's scale-down (or `REAP_EMPTY_AFTER`).
- Every tick is logged, and the CSV becomes the graph of replicas vs. request rate over time.

So all the layers scale together: more load gives more containers, and that gives more VMs.

---

## 9. Part 2: a git push reaching production (deploy owners' pipeline, using my rolling update)

**Read it:** left to right is one pipeline run. Every diamond is a check; a failure goes to *Pipeline stops* (or rollback after production), success keeps moving right until *In production*.

```mermaid
flowchart LR
    PUSH["git push to main<br/>(SaaS repo)"] --> TEST["Runner: lint + unit tests"]
    TEST -->|"fail"| STOP["Pipeline stops<br/>(evidence for D4)"]
    TEST -->|"pass"| BUILD["Build image saas:sha<br/>push to public registry"]
    BUILD --> STG["paasctl deploy saas-staging saas:sha<br/>paasctl wait saas-staging"]
    STG --> SMOKE1{"curl staging<br/>/health + one page"}
    SMOKE1 -->|"fail"| STOP
    SMOKE1 -->|"ok"| PROD["paasctl deploy saas saas:sha<br/>paasctl wait saas"]
    PROD --> ROLL["controller.py rolling update:<br/>new replica up, old one out of nginx, deleted,<br/>repeat: no downtime"]
    ROLL --> SMOKE2{"curl production"}
    SMOKE2 -->|"ok"| DONE["In production"]
    SMOKE2 -->|"fail"| BACK["paasctl deploy saas previous-sha<br/>(rollback)"]
```

### What this shows

This is **CI/CD**, how a code change gets to production without anyone touching servers. The deploy owners built this. It relies on my controller's rolling update.

1. A push to `main` triggers the runner: lint + unit tests. If they fail, it stops there (that failure is evidence for D4).
2. Build the image `saas:<commit-sha>` and push it to the registry.
3. Deploy to **staging** first and smoke-test `/health` and one page.
4. If staging is OK, deploy the same image to **production**. The controller does a rolling update: it starts one new replica, then takes out one old one, and repeats, so there is **zero downtime**.
5. Smoke-test production. If that fails, **roll back** by deploying the previous sha.

---

## 10. Who blocks whom (team view)

**Read it:** an arrow `A --> B` means *B cannot start until A is done*. Find a box and follow arrows backward to see what it waits on; everything ends at the demo. Yellow = my tasks.

```mermaid
flowchart LR
    X0["Everyone: laptop homework<br/>Linux, nested KVM, packages"]
    N1["ME: hub host campus link test<br/>+ cluster.conf edits"]
    X1["Role 1: hub init/build/up,<br/>laptops join, spokes Ready"]
    N4["ME: edge up, EDGE_ALLOW"]
    X2["Role 3: cloud API, portal,<br/>test tenant"]
    D1["ME + role 1: D1 evidence<br/>(25%)"]
    X3["Role 3: container service,<br/>PaaS tenant + quota"]
    X5["Role 5: spread policy,<br/>max-hosts, scale-down"]
    R2["ME: router + controller<br/>on real cluster"]
    X6["Deploy owners: CLI, runner,<br/>CI/CD, IaC (D3)"]
    X7["SaaS owner: public image<br/>with /health"]
    R5["ME: laptop pull rehearsal"]
    R6["ME: load test + graph<br/>(D4)"]
    X8["Metering owner:<br/>requests per app"]
    DEMO["Demo 22/12 08.00<br/>(D5)"]

    X0 --> X1
    N1 --> X1
    X1 --> N4
    N4 --> D1
    X2 --> D1
    X1 --> X2
    X2 --> X3
    X3 --> R2
    N4 --> R2
    X5 --> R2
    X6 --> R2
    R2 --> R5
    R2 --> R6
    X7 --> R6
    R2 --> X8
    R2 --> X6
    D1 --> DEMO
    R5 --> DEMO
    R6 --> DEMO
    X6 --> DEMO
    X8 --> DEMO

    style N1 fill:#ffe9b3,stroke:#c48a00
    style N4 fill:#ffe9b3,stroke:#c48a00
    style D1 fill:#ffe9b3,stroke:#c48a00
    style R2 fill:#ffe9b3,stroke:#c48a00
    style R5 fill:#ffe9b3,stroke:#c48a00
    style R6 fill:#ffe9b3,stroke:#c48a00
```

### What this shows

This is the **team dependency order**: an arrow means "this has to be done before that can start". Yellow are my tasks.

- Everyone first prepares their laptop (Linux, nested KVM).
- I check the hub host's campus link and `cluster.conf`, then role 1 brings up the hub and joins the spokes.
- With the cluster up I start the edge. Together with role 3's API and test tenant, that gives the **D1 evidence (25%)**.
- Role 3's container service + PaaS quota, role 5's host policy, the edge and the deploy owners' tooling are all needed before **my router + controller** can run on the real cluster.
- After that I can rehearse the laptop pull and run the load test (which also needs the SaaS image). Metering and CI/CD build on the controller too.
- Everything comes together at the **demo on 22/12 at 08.00 (D5)**.
