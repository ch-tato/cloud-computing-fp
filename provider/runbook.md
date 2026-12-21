# Provider runbook

Run cluster commands on the hub PC (`<hub>`) from the `vdc-cluster` folder with `sudo ./cluster.sh ...`. Run `hubctl` commands through `sudo ./cluster.sh hubctl ...`.

Record every cluster change in the [team log](team-log.md): date, who, command and why.

## Contents

1. [Add a laptop](#1-add-a-laptop)
2. [Remove a laptop (planned)](#2-remove-a-laptop-planned)
3. [Onboard a tenant](#3-onboard-a-tenant)
4. [Recover after a laptop is lost](#4-recover-after-a-laptop-is-lost)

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
