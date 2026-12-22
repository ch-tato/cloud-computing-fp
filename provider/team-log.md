# Team log

One line per change to the cluster. Times in UTC (WIB minus 7 hours).

<!--
How this log was filled (remove this comment before the report):
- Hub commands: cloud2023/vdc-cluster/logs/cluster.log on <hub>. Its clock is WIB, so 7 hours were subtracted.
- Placements: ./cluster.sh sched log (already UTC). Acceptance test: evidence/phase-5/p5-09-acceptance-test.txt.
- Repo, PaaS and pipeline rows: git commits (UTC).
- "≤ HH:MM" = done before that time (the log entry or commit that proves it); the exact time is not known.
- TODO = still to fill in (mostly who typed it on <hub>, and the laptops' own join times from their logs/cluster.log).
-->

| Date (UTC) | Who | Host | Command / action | Why |
|---|---|---|---|---|
| 2026-12-20 12:20 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh host init 1` | Phase 1: this lab PC is host 1, the fixed main PC (Rule 5) |
| 2026-12-20 12:21 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh init` | Phase 1: lab SSH key, underlay bridge `br-under` (MTU 1600) |
| 2026-12-20 12:23 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh build` | Phase 1: build the hub and spoke images |
| 2026-12-20 12:27 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh up` | Phase 1: start the hub VM |
| 2026-12-20 12:34 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh host export vdc-host-pcN.tar --remote N` for N = 2, 3, 4, 5 | One join bundle per laptop; `--remote`: the laptops join over WireGuard through the campus network, not over a shared switch |
| 2026-12-20 12:44 to 13:07 | Rafi Faheem Aziz | `<laptop-2>`..`<laptop-5>` | `./cluster.sh host init N`, `net-up`, `spoke add 2` (WireGuard endpoint `<hub>`) | Phase 1: every laptop joins as two spokes, hv201..hv502 (first guest placed on hv401 at 13:24) |
| 2026-12-20 13:10 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh autostart on`, `./cluster.sh boot` | The hub, edge and cloud API come back by themselves after a reboot |
| 2026-12-20 13:24 | Rafi Faheem Aziz | `<hub>` | Test guests of tenant `tenant-a` placed on the spokes (e.g. `a4` on hv401) | Phase 1 done-when: a test guest runs on each laptop |
| 2026-12-20 13:27 | TODO | `<hub>` | `./cluster.sh cloud install` | Phase 2: install the cloud API |
| 2026-12-20 13:28 | TODO | `<hub>` | `./cluster.sh cloud start`; set the provider password; start `portal.py` | Phase 2: cloud API (:36100) and portal (:8080) |
| 2026-12-20 13:41 | TODO | `<hub>` | `./cluster.sh mtu-check` (twice) | Check that 1600-byte underlay frames pass the tunnels |
| 2026-12-20 13:47 | TODO | `<hub>` | `GUEST_SSH_PASSWORD=no` and `EDGE_ALLOW=<campus-range>/18` in `cluster.conf`, then `./cluster.sh edge up` | Phase 2: edge ports reachable from campus only; guest SSH by key only |
| 2026-12-20 ≤ 14:31 | TODO | `<campus-pc>` | Opened `/docs` and the portal, created a VM, SSH through its guest port | D1 done-when (evidence `p2-02`..`p2-06`) |
| 2026-12-20 14:22 | TODO | `<hub>` | `./cluster.sh image add alpine <alpine-3.22.8 cloud-init image> --user alpine --mem 512` | Phase 3: Alpine image for VMs and container hosts |
| 2026-12-20 ≤ 14:34 | TODO | `<hub>` | Flavors, default quotas; `python3 vdc_containers.py --api http://127.0.0.1:36100 --host-image alpine --host-flavor medium --max-hosts 2` | Phase 3: service catalog and container service |
| 2026-12-20 14:34 | TODO | `<campus-pc>` | Tenant `tenant-b` ran `nginx:alpine` from the portal (host `ctr-tenant-b-1` on hv202), reached it on a campus port | Phase 3 done-when (evidence `p3-04`, `p3-05`) |
| 2026-12-20 ≤ 15:27 | TODO | `<hub>` | `cp cloud2023/vdc-portal/metrics.json provider/metrics.json`, set prices | Phase 4: meter config in our repo, not in the kit |
| 2026-12-20 ≤ 15:27 | TODO | `<hub>` | `vdc_meter.py -c provider/metrics.json --password-file ~/.meter-pass --check`, then the loop | Phase 4: check the meter, then meter every 5 min (evidence `p4-04`, `p4-05`) |
| 2026-12-20 15:12 | Rafi Faheem Aziz | `<hub>` | `./cluster.sh mtu-check`, `host show`, `mtu-check` | Health sweep of the hub and every laptop: tunnels, MTU, autostart. |
| 2026-12-20 15:31 | Ayesha Nayla Satrio | `<hub>` | `./cluster.sh sched install ~/laptopspread.sh` | Phase 4: install our placement policy (`provider/scheduler/laptopspread.sh`) |
| 2026-12-20 15:43 | TODO | `<hub>` | Meter loop stopped by hand (last sample 15:43) | TODO: why it was stopped. Rounds until the restart are not metered |
| 2026-12-20 15:57 | Ayesha Nayla Satrio | `<hub>` | `SCHED_DEFAULT=laptopspread` in `cluster.conf`; `./cluster.sh sched mode active` | Phase 4: the policy really places guests, spread over laptops (evidence `p4-10`, `p4-11`) |
| 2026-12-20 ≤ 16:31 | Ayesha Nayla Satrio | `<hub>` | Restarted `vdc_containers.py` with `--max-hosts 5` | 2 hosts per tenant were too few for replicas spread over laptops (evidence `p4-12`) |
| 2026-12-20 ~18:20 | TODO | `<hub>` | Meter loop started again | Needed before the acceptance test |
| 2026-12-20 18:25 | TODO | `<hub>` (portal, admin) | Onboard tenant `tenant-c`, admin `customer1`, internet on, default quota | Phase 5: the provider creates the customer's tenant |
| 2026-12-20 18:28 | TODO | `<campus-pc>` (customer) | Container `web` (`nginx:alpine`): host `ctr-tenant-c-1` (hv302) failed, "dockerd did not start" | Phase 5 T3 attempt 1 failed; the provider did not touch the tenant |
| 2026-12-20 18:32 | TODO | `<campus-pc>` (customer) | Customer deleted the failed container and ran it again: `ctr-tenant-c-2` (hv402), port 47001 | Phase 5 T3 attempt 2 passed |
| 2026-12-20 18:39 | TODO | `<campus-pc>` (customer) | Customer deleted the empty host `ctr-tenant-c-1` | It was billed as a medium VM while empty (finding 1 of the acceptance test) |
| 2026-12-20 18:45 | TODO | `<campus-pc>` | Acceptance test T1-T8 passed, customer account only | D2 done-when (evidence `p5-01`..`p5-09`) |
| 2026-12-21 04:03 | TODO | `<hub>` | `./cluster.sh mtu-check` | Underlay check at the start of the day |
| 2026-12-21 TODO | TODO | `<hub>` | Restarted in tmux: `vdc_containers.py ... --max-hosts 5`, `portal.py ... --addon containers=... --meter-config provider/metrics.json`, `vdc_meter.py -c provider/metrics.json` | TODO: why (the services were down / the portal needed the meter config for "Additional metrics") |
| 2026-12-21 TODO | TODO | `<hub>` | `Ctrl-C` sent to the wrong tmux pane (`vdc:0`) stopped the container service for about 15 min; restarted with the same arguments | Incident: the PaaS controller could not manage containers and the meter lost container metrics for those rounds (runbook section 5) |
| 2026-12-21 ≤ 07:01 | TODO | `<hub>` (portal, admin) | Onboard tenant `paas` (user `alice`) | Phase 6: the PaaS runs as a normal tenant (Rule 2, evidence `p6-01`, `p6-02`) |
| 2026-12-21 07:01 | TODO | `<campus-pc>` | First PaaS apps: container hosts `ctr-paas-1` (hub), `ctr-paas-2` (hv201), then `ctr-paas-3..5` (hv301, hv401, hv501) at 07:35-07:38 | Phase 6: replicas spread over laptops by `laptopspread` |
| 2026-12-21 07:20 | Ayesha Nayla Satrio | GitHub, laptop | Pushed the SaaS (Linkwize) to `saas/`: app with sign-up and per-customer data, `/health`, `/usage`, `Dockerfile`, `deploy.sh`, tests, pipeline draft | Phase 7: the multi-tenant SaaS (commits `2bc4bd0`, `b628d11`) |
| 2026-12-21 07:54 | mamahda | `<campus-pc>` | `./paas/up.sh` on an empty `paas` tenant (`ctr-paas-1`, `ctr-paas-2` created again), then again: `changed=0`, vdc.py "no changes" | D3: IaC rebuilds the PaaS, second run changes nothing (evidence `p6-14`..`p6-17`) |
| 2026-12-21 ≤ 09:09 | Rafi Faheem Aziz | `<campus-pc>` | Installed the self-hosted GitHub Actions runner (label `vdc`); ran `runner-smoke.yml` | CI runner on a campus PC outside the cluster |
| 2026-12-21 09:27 | Ayesha Nayla Satrio | GitHub, laptop | Pushed `provider/runbook.md`, `provider/scale-down.md`, `provider/scale-down/scale_down.py` and `provider/scheduler/laptopspread.sh` | Phase 4: runbook and scale-down procedure |
| 2026-12-21 11:51 | Ayesha Nayla Satrio | GitHub, laptop | `saas/smoke.sh`: `/health` check retries for up to 2 min. The push started the saas pipeline: test, build, staging and production green (run `50794734832`) | A new replica needs a few seconds before it answers; D4: a push reaches production (commit `e102a28`) |
| 2026-12-21 11:54 | TODO | `<campus-pc>` | PaaS scaled out: container hosts `ctr-paas-3..5` again on hv301, hv401, hv501 | More replicas, each on its own laptop |
| 2026-12-21 12:54 | mamahda | `<campus-pc>` | PaaS controller as a systemd user unit (`paas-controller`) | `up.sh` needs no sudo (evidence `p6-21`) |
| 2026-12-21 ≤ 13:26 | mamahda | `<campus-pc>` | A teammate deployed, opened and deleted a sample app with `paasctl.py` | D3 done-when (evidence `p6-18`..`p6-20`) |
| 2026-12-21 13:46 | Rafi Faheem Aziz | GitHub, `<campus-pc>` | Pushed a commit that breaks `test_health`: the saas pipeline stopped at the test job | D4: a failing test stops the pipeline (evidence `p7-05`) |
| 2026-12-21 13:50 | Rafi Faheem Aziz | GitHub, `<campus-pc>` | Pushed the fix: test, build, staging, production green | D4: a push reaches production through the pipeline (evidence `p7-06`) |
| 2026-12-21 13:51 | Rafi Faheem Aziz | `<campus-pc>` | Container host `ctr-paas-3` (hv301) created again, also at 14:01 and 14:31 | The host kept failing ("dockerd did not start": the cgroups service was not running on the Alpine host). The failed hosts filled the tenant to `--max-hosts 5`, so saas run #4 stopped at staging. Fixed by starting cgroups before docker in the host setup script on `<hub>` (one-line local change), then deleting the failed host and creating it again |
| 2026-12-21 ≤ 14:17 | mamahda | `<campus-pc>` | `paasctl.py deploy` from a git URL, then delete | Phase 6: deploy an app from a git URL (evidence `p6-22`, `p6-23`) |
| 2026-12-21 14:23 | Raynald Ramadhani Fachriansyah | `<hub>` | New `provider/metrics.json` (vm-hours, container-hours, app-hours, app-requests, customer-requests); meter loop restarted in `vdc:0` with it | Phase 7: metering at three levels; reconcile windows start here |
| 2026-12-21 ≤ 14:55 | Rafi Faheem Aziz | GitHub, `<campus-pc>` | Infra pipeline: plan, apply, second run unchanged | Phase 6 CI/CD (evidence `p7-07`..`p7-09`) |
| 2026-12-21 15:45 | Rafi Faheem Aziz | GitHub, `<campus-pc>` | Demo rehearsal: pushed a one-line landing-page change, reached production through the saas pipeline | Rehearse demo step 2 |
| 2026-12-21 19:41 | Muhammad Quthbi Danish Abqori | `<campus-pc>`, laptop | Two customers (`toko-ani`, `toko-budi`) signed up on the live SaaS; each sees only its own links and its own `/api/usage`; `pytest -k isolated` passed | D4: two separate customers (evidence `p7-13`..`p7-15`) |
| 2026-12-21 ~20:05 | Muhammad Quthbi Danish Abqori | GitHub, `<campus-pc>` | `paas/router/vdcpaas.py`: router sends `proxy_set_header Host $http_host` (was `$host`); pushed to main, paas-infra apply ran `up.sh` and restarted `paas-controller` (green) | Short links of the SaaS lost the campus port (`<hub>/ani-its` instead of `<hub>:47100/ani-its`): nginx `$host` drops the port |
| 2026-12-21 ~20:15 | Muhammad Quthbi Danish Abqori | `<campus-pc>` | Installed the load-test tool without apt: `GOBIN=$HOME/bin go install github.com/rakyll/hey@v0.1.4` | apt on `<campus-pc>` has broken dependencies (not fixed, to keep the runner safe before the demo); hey v0.1.5 needs a newer Go |
| 2026-12-21 20:23 | Muhammad Quthbi Danish Abqori | `<campus-pc>` | `REAP_EMPTY_AFTER=120` added to `~/paas.env`; `systemctl --user restart paas-controller` | The controller deletes container hosts that stay empty for 120 s, so the host count goes down after load (D4 graph, scale-down procedure) |
| 2026-12-21 ~20:35 | Muhammad Quthbi Danish Abqori | `<campus-pc>` | `paasctl.py autoscale saas 1 4 20` | Autoscale the SaaS: 1-4 replicas, one per 20 req/s at the router |
| 2026-12-21 20:36 | Muhammad Quthbi Danish Abqori | `<campus-pc>` | `tools/loadtest.sh http://<hub>:47100/` (idle 60 s, ~10 req/s 60 s, ~100 req/s 180 s, stop 300 s); `tools/plot.py` on the scaler.csv rows of the run | D4: replicas 1 → 2 → 3 → 4 → 3 → 2 → 1, container hosts 3 → 4 → 5 → 4 → 3 (empty hosts reaped after 120 s). Heavy phase 93.6 req/s; 3708 of 16855 responses were 502 while replicas were added (evidence `p7-16`, `loadtest/`) |
| 2026-12-21 21:40 | Muhammad Quthbi Danish Abqori | `<campus-pc>` | `paasctl.py scale saas 2` (autoscale off for the drill): `saas-router` on `ctr-paas-2` (`<laptop-2>`), `saas-1` on `ctr-paas-4` (`<laptop-4>`), `saas-2` and `saas-db` on `ctr-paas-1` (hub) | Laptop-pull drill: two replicas on different machines, a fixed replica count so the drill is easy to read |
| 2026-12-21 ≤ 22:17 | Muhammad Quthbi Danish Abqori | `<laptop-5>` | Network of `<laptop-5>` cut and restored twice by mistake (wrong PC) | No effect: it carries nothing of `saas`, and hv501/hv502 never went `NotReady` |
| 2026-12-21 22:17 | Muhammad Quthbi Danish Abqori | `<laptop-4>`, `<campus-pc>`, `<hub>` | Drill (a): cut the network of `<laptop-4>` (carries `saas-1`). Health check every 1 s from `<campus-pc>`. 22:17:58 `LOST HOST ctr-paas-4`, 22:18:15 controller created `saas-1` again on `ctr-paas-3` (`<laptop-3>`). Network restored afterwards | No full outage: `saas-2` on the hub kept answering. 22:17:13-22:17:25 every other request timed out (round robin to the dead replica, ~12 s); 2 more failures at 22:18:15-22:18:18 while the new replica joined. 6 failed of 1540 checks (evidence `p8-01`..`p8-03`) |
| 2026-12-21 22:30 | Muhammad Quthbi Danish Abqori | `<laptop-2>`, `<campus-pc>`, `<hub>` | Drill (b), worst case: cut the network of `<laptop-2>` (carries `saas-router` on `ctr-paas-2`). Health check every 1 s from `<campus-pc>`. 22:31:09 `LOST HOST ctr-paas-2` (also took `saas-staging-2` and `saas-staging-router`), 22:31:19 controller created `saas-router` again on `ctr-paas-1` (hub), 22:31:27 `saas` URL back. `saas-staging` back at 22:31:32 on `ctr-paas-3` (a first try on hv401 failed: `address 10.20.4.101 released`, `<laptop-4>` still rejoining). Network restored afterwards | Full outage 22:30:35-22:31:27 UTC = 52 s, no manual command, under the 5-minute limit. Detection took 34 s (first failure to `LOST HOST`), repair 18 s. Router now on the hub, which is never pulled (evidence `p8-04`) |
| 2026-12-22 | Muhammad Quthbi Danish Abqori | laptop (git) | Repo cleanup: removed `runner-smoke.yml`, filled the root `README.md`, took the task sheet and planning notes out of git (`.gitignore`) | Repo layout as the spec asks (`provider/`, `paas/`, `saas/`, `evidence/`, `report.pdf`). Nothing under `paas/`, `saas/`, `provider/` or `cloud2023/` changed, so the hub, the runner and the pipelines are unaffected |
