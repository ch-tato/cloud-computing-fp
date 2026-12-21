# Provider runbook

Run cluster commands on the hub PC (`<hub>`) from the `vdc-cluster` folder with `sudo ./cluster.sh ...`. Run `hubctl` commands through `sudo ./cluster.sh hubctl ...`.

Record every cluster change in the [team log](team-log.md): date, who, command and why.

## Contents

1. [Add a laptop](#1-add-a-laptop)
2. [Remove a laptop (planned)](#2-remove-a-laptop-planned)
3. [Onboard a tenant](#3-onboard-a-tenant)
4. [Recover after a laptop is lost](#4-recover-after-a-laptop-is-lost)
5. [Metering and billing](#5-metering-and-billing)

## 1. Add a laptop

Use this when capacity is short or a laptop has been replaced. The new laptop must be on the same switch or VLAN as the others, and the switch must pass 1600-byte frames.

1. On the new laptop (`<laptop-N>`), run the commands below. `N` is its host ID and `<NIC>` is the uplink NIC with no IP address.

   ```
   mkdir vdc-cluster && tar xf vdc-host-bundle.tar -C vdc-cluster && cd vdc-cluster
   sudo ./cluster.sh host init N <NIC>
   sudo ./cluster.sh net-up
   sudo ./cluster.sh mtu-check
   sudo ./cluster.sh spoke add 2
   sudo ./cluster.sh autostart on
   ```

   `vdc-host-bundle.tar` comes from `sudo ./cluster.sh host export` on the hub PC. It holds the join token and the SSH key, so copy it only to team laptops.

2. On the hub PC, check the members:

   ```
   sudo ./cluster.sh hubctl nodes
   ```

   Both new spokes (`hvN01`, `hvN02`) must show `Ready` with about 1977 MB of RAM.

3. Place a test guest on one of the new spokes (`hubctl vm add <tenant> test hvN01`), check that it boots, then delete it.

If `mtu-check` fails and the switch cannot be changed, set `UNDERLAY_MTU=1500` and `TENANT_MTU=1450` in `cluster.conf` on every PC and rebuild the images.

## 2. Remove a laptop (planned)

1. Find what runs on its spokes:

   ```
   sudo ./cluster.sh hubctl vms
   ```

2. Empty the spokes and wait until they hold no guest.
   - Delete empty container hosts with the [scale-down procedure](scale-down.md).
   - Delete guests that can be recreated (`hubctl vm del NAME`).
   - For container hosts that still run containers, tell the PaaS owner. The controller recreates the replicas on other hosts.

3. On the laptop, stop and remove the spokes. `rm` refuses while guests still exist on them.

   ```
   sudo ./cluster.sh stop hvN01
   sudo ./cluster.sh stop hvN02
   sudo ./cluster.sh rm hvN01
   sudo ./cluster.sh rm hvN02
   sudo ./cluster.sh autostart off
   ```

4. On the hub PC, remove the members from the list and check:

   ```
   sudo ./cluster.sh hubctl node del hvN01
   sudo ./cluster.sh hubctl node del hvN02
   sudo ./cluster.sh hubctl nodes
   ```

5. Check that the remaining capacity is enough for the tenants (`--max-hosts`, quotas).

## 3. Onboard a tenant

1. Open the cloud API docs page and log in as `admin` with **Authorize**. Get the password with `sudo ./cluster.sh cloud admin`.

2. Send `POST /provider/tenants`:

   ```
   {"name": "<tenant>", "vni": <free VNI>, "subnet": "10.<VNI>.20.0/24",
    "admin_username": "<admin user>", "admin_password": "<password>"}
   ```

   Leave out `vni` and `subnet` to take the next free values.

3. Set the quota with `PUT /provider/tenants/{name}/quota` so the tenant can run its container hosts. A `medium` container host has 2 vCPU and 1024 MB, so a tenant that may run N hosts needs at least N VMs, 2N vCPU and 1024N MB.

4. If the tenant's VMs must pull images, turn its internet access on:

   ```
   sudo ./cluster.sh hubctl tenant set <tenant> internet on
   ```

5. Hand over the login. The tenant admin logs in, adds an SSH key (`hubctl key add` or the API) and creates users with `POST /tenant/users`.

6. Check the result. Logged in as the tenant admin, `GET /tenant/me` shows the network, quota and usage. `sudo ./cluster.sh hubctl tenants` lists the tenant.

A tenant made with `hubctl` before the API existed appears under `GET /provider/unmanaged`. Adopt it with `POST /provider/import`, then give it an admin with `POST /provider/users`.

## 4. Recover after a laptop is lost

Use this when a laptop is unplugged, powered off or has crashed. Its two spokes disappear together.

1. Confirm the loss. After three missed polls (a few tens of seconds) the spokes show `NotReady`:

   ```
   sudo ./cluster.sh hubctl nodes
   ```

2. List what was on them:

   ```
   sudo ./cluster.sh hubctl vms
   ```

   Guests on node `hvN01` or `hvN02` are down. Container hosts (`ctr-<tenant>-N`) among them took their containers with them.

3. Let the PaaS controller replace the containers. It sees the missing replicas and creates new ones, and the scheduler (`laptopspread`) places new container hosts on the remaining laptops. Check that the new hosts are on laptops that are still up:

   ```
   sudo ./cluster.sh hubctl vms
   ```

4. If a tenant is at its `--max-hosts` limit, the new host cannot be created. Delete a dead host first, or raise `--max-hosts`. Raising it needs a restart of the container service, so tell its owner.

5. Once you know the laptop will not return, delete the dead guests (`hubctl vm del NAME`), then run `hubctl node del hvN01` and `hubctl node del hvN02`.

6. If the laptop comes back, power it on. With `autostart on`, its spokes start by themselves and rejoin the hub. Check that `hubctl nodes` shows `Ready`. A name that was already deleted joins again as a new member.

7. Record in the team log the time from unplugging until the service answered again, and the commands used.

If the dead laptop carried the only Postgres container, its data is gone. Keep the database on a spoke of the hub PC.

## 5. Metering and billing

The meter (`vdc_meter.py`), the portal and the container service run on the hub PC (`<hub>`) in tmux. Before sending any key to a window, list what runs in each pane with `tmux list-panes -a -F '#{session_name}:#{window_index}.#{pane_index} #{pane_pid} #{pane_current_command}'`: a window can hold another service, and `Ctrl-C` in the wrong pane stops it. On 21/12 the session `vdc` window 0 held three panes: 0 = meter loop, 1 = container service, 2 = portal. A `Ctrl-C` sent to the wrong pane stopped the container service for about 15 minutes; the PaaS controller could not manage containers and the meter lost its container metrics for those rounds. The meter asks the cloud API every round and stores the usage; the portal shows it as the invoice and the usage report. Credentials live only in files in a home folder, mode 600: `~/.meter-pass` on the hub PC, and `~/.router-token` and `~/.usage-token` on pc-campus. They are never written in the repo, `metrics.json` or the report.

### Start order after a reboot

1. Container service (`vdc_containers.py`, with the `--max-hosts` and flavor options it ran with).
2. Portal (`portal.py`, with `--addon containers=...` and `--meter-config provider/metrics.json`, otherwise the invoice has no "Additional metrics").
3. Meter loop (`vdc_meter.py -c provider/metrics.json --password-file ~/.meter-pass`, user `meter`).

Read the exact arguments of a running process with `pgrep -af <name>` before stopping it, and start it again with the same arguments. The request metrics reach pc-campus with `ssh pc-campus@<pc-campus address> ...`; the hub user needs a key that pc-campus accepts (`ssh-copy-id`). Test with `ssh -o BatchMode=yes pc-campus@<pc-campus address> 'echo ok'`: it must print ok without asking for a password.

### Check that it is alive

```
ss -ltn | grep -E ':(8080|8091|36100) '        # portal, container service, cloud API
pgrep -af 'vdc_containers|portal.py|vdc_meter'
```

The meter keeps its data in `state/meter.db`. A gap in the report means the meter was not running. Only a running meter meters.

### Read a report

The meter stamps rounds in UTC. `--since` takes a UTC date, so in Indonesia (UTC+7) the date is one day behind between 00:00 and 07:00 local time. A `--since` that is too late gives an empty report.

```
cd ~/cloud-computing-fp/cloud2023/vdc-portal
VDC_METER_USER=meter python3 vdc_meter.py -c ~/cloud-computing-fp/provider/metrics.json \
  --password-file ~/.meter-pass --report --since <UTC date> --tenant <tenant>
```

### Request metrics (PaaS and SaaS)

The router and the SaaS `/usage` endpoint give running totals. `provider/meter/usage_delta.py` turns them into the amount since the last round and keeps the last total in `~/.meter-state/`. It runs on pc-campus (copy it to `~/usage_delta.py` there), because the campus ports are forwarded by the hub PC and cannot be reached from the hub PC itself. The meter calls it through ssh. Test it by hand on pc-campus, only with `--dry-run`:

```
LAB_PC=<hub campus address> PAAS_TENANT=paas python3 ~/usage_delta.py router --app <app>:<campus port> --dry-run
LAB_PC=<hub campus address> PAAS_TENANT=paas python3 ~/usage_delta.py saas   --app <app>:<campus port> --dry-run
```

A real run, including the meter's `--check`, advances the state, so the requests of that moment are not reported again. Do not run `--check` during the demo. If an endpoint is down the app is skipped and the next round catches up. If a router is recreated its counter restarts at 0, and the script counts the new total.

`provider/meter/app_hours.py` runs on the hub PC (copy it to `~/app_hours.py`) and counts the running containers of each PaaS app (`<app>-<number>` replicas and `<app>-router`; the database is counted under `saas` with `--group saas-db=saas`). Failed or still-creating containers are not counted.

The metrics are in `provider/meter/metrics-part2.json` and in `provider/metrics.json`. Tests: `cd provider/meter && python3 -m unittest -v`.

### Three levels must add up

The report has VM-hours (`vm-hours`, the container hosts among them; price 0 because VMs are billed by disk and by container vCPU), container-hours (`container-hours`) and requests (`app-requests` at the router, `customer-requests` per customer). Customer requests are always lower than the router total: the landing, login and sign-up pages, `/health` and `/usage` belong to no customer, and nginx also counts the reads of its own status page. The controller reads it every 5 s (about 0.2 request/s per app, about 720 per hour, even with no traffic) and the meter reads it once per round. Subtract that known polling, and state the remaining gap in the report.

`meter/reconcile.py` checks the three levels in one run (container-hours per app against `app-hours`, containers per host, customer requests against the router total). Pass a `--since` later than the last `metrics.json` change, so that every metric covers the whole window:

```
cd ~/cloud-computing-fp/cloud2023/vdc-portal
python3 vdc_meter.py -c ~/cloud-computing-fp/provider/metrics.json --password-file ~/.meter-pass --report \
    --since <UTC time, e.g. 2026-12-21T14:30:00Z> --tenant paas \
  | python3 ~/cloud-computing-fp/provider/meter/reconcile.py --app saas --app saas-staging --group saas-db=saas
```
