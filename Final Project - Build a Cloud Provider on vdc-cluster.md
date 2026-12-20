# **Final Project: Build a Cloud Provider on vdc-cluster**

## **Overview**

Your team of five becomes a cloud provider. You build the cloud from the vdc-cluster kit on your own laptops, then use your own services to run a platform (PaaS) and an application (SaaS) on top of it.

* **Part 1: be the provider.** Build the data center from your laptops, then offer virtual machines (IaaS) and containers (CaaS) through a self-service API and portal, with metering and billing.  
* **Part 2: be your own customer.** Build a PaaS on top of your container service, deploy a multi-tenant SaaS application on that PaaS, and show it scaling, being billed, and surviving the loss of a laptop.

By the end, your cloud must show all five NIST essential characteristics: on-demand self-service, broad network access, resource pooling, rapid elasticity and measured service. Each one needs evidence, not just a claim.

## **The layers**

You build four layers, and each one uses only the API of the layer below it, with a tenant token.

![the four layers on your laptops][image1]

the four layers on your laptops

The hub host stays in place for the whole project. Any of the other laptops can leave at any time, and your services must cope with that.

## **Before Phase 1: your laptop (homework)**

Every laptop must pass this checklist before the first class. Phase 1 is for building the cluster, not for installing Linux.

* ☐ Linux installed, with root access (native or dual boot; Windows and macOS hosts don't work, because nested KVM is needed)  
* ☐ Virtualization (VT-x or AMD-V) turned on in the BIOS  
* ☐ Nested KVM on: cat /sys/module/kvm\_intel/parameters/nested (or kvm\_amd) prints Y or 1  
* ☐ At least 8 GB RAM and 20 GB free disk  
* ☐ An Ethernet port or USB Ethernet adapter, and a cable  
* ☐ Suspend on lid close and on idle turned off (a sleeping laptop takes its spokes down)  
* ☐ The host packages listed in the kit's README.md installed (QEMU/KVM and the networking tools)  
* ☐ The kit unpacked in your home folder; ./cluster.sh prints its help

Send the output of lscpu, free \-h, df \-h \~ and the nested-KVM check to your lecturer before Phase 1\.

## **Rules**

1. **Use the kit as it is.** Don't change cluster.sh, hubctl or the cloud API. Settings go in cluster.conf; everything you build goes in your own repo.  
2. **Each layer talks to the one below only through its API**, with a tenant account and token. The PaaS never calls hubctl or docker on a host directly; it calls the container service. The SaaS never touches the PaaS internals.  
3. **Everything above the provider is code.** Your PaaS and SaaS must rebuild from an empty tenant with one command (Ansible or vdc.py). Running it a second time must change nothing.  
4. **Use single containers and campus ports.** Don't build on Compose stacks or floating IPs.  
5. **The hub stays on one fixed machine** (the lab PC, or one wired laptop that never leaves). Every other laptop is a spoke host.  
6. **No real IP addresses in the report or slides.** Write \<lab-pc\>, \<hub\>, \<laptop-3\>.  
7. **Keep a team log**: one line per change to the cluster (date, who, command, why). It goes in the report.

## **Roles**

Each student owns one provider role in Part 1 and one part of the platform in Part 2\. You help each other, but each role has one owner who answers for it at the demo.

**Part 1: provider roles**

| Role | You own | Characteristic you prove |
| :---- | :---- | :---- |
| 1\. DC operations | the hub, laptops joining as spoke hosts, spoke capacity, the node runbook, recovering a lost laptop | Resource pooling |
| 2\. Network and access | the edge on the hub host, EDGE\_ALLOW, campus ports, jump host, web consoles, access from another campus PC | Broad network access |
| 3\. Service catalog | tenants, accounts, quotas, flavors, images, the container service, the portal | On-demand self-service |
| 4\. Metering and billing | prices, vdc\_meter.py metrics (VMs, containers, tunnels), usage reports, invoices, the audit log | Measured service |
| 5\. Capacity and placement | the scheduler policy, container-host limits, adding and removing container hosts | Rapid elasticity |

**Part 2: platform and application**

| Part | Owner(s) | What it does |
| :---- | :---- | :---- |
| PaaS deploy API/CLI | 2 students | an app (image or git URL) becomes a running container with a campus URL; env vars, logs, replicas, delete; the CI/CD pipelines |
| PaaS router and scaling | 1 student | an nginx router in front of each app's replicas; scaling by request rate; moving an app off a lost host |
| SaaS application | 1 student | a multi-tenant app (helpdesk, link shortener or notes): sign-up, data kept apart per customer |
| Metering for PaaS and SaaS | 1 student | app-hours and requests per PaaS app, usage per SaaS customer, as vdc\_meter.py command metrics |

The team decides who takes which role and sends the list at the start of Phase 1\.

## **Part 1: build the provider**

By the end of Phase 5, an outside customer can sign up, run a container, reach it from campus and get an invoice, without your help.

**Phase 1: the data center** (role 1 leads)

1. Choose the hub host and assign each laptop a host ID. Write the host-ID and address plan (laptop → host ID → spoke names).  
2. On the hub host: ./cluster.sh init, build, up.  
3. Connect every laptop to the switch. Set UPLINK\_NIC and join each laptop as an extra PC, following the multi-PC section of README.md. Then spoke add on each one.  
4. Done when: hubctl nodes shows every laptop's spokes Ready, and a test guest runs on each laptop.

**Phase 2: access** (roles 2 and 3 lead)

1. Start the cloud API and the portal; set the provider password.  
2. ./cluster.sh edge up; set EDGE\_ALLOW to the campus range you need.  
3. Done when (D1): from a campus PC outside the cluster, you open /docs and the portal, log in as a test tenant, create a VM and SSH to it through its guest port.

**Phase 3: the catalog and the container service** (role 3 leads)

1. Define flavors, images and default quotas. Write a one-page service catalog (what you sell, sizes, limits).  
2. Install vdc-containers with the plain alpine host image; connect it to the portal with \--addon containers=….  
3. Done when: a tenant runs an nginx container from the portal and reaches it on a campus port.

**Phase 4: metering, billing and placement** (roles 4 and 5 lead)

1. Set prices for every flavor. Configure vdc\_meter.py with at least VM-hours, container vCPU-hours and tunnel-hours; run \--check, then the loop.  
2. Choose a scheduler policy and mode (cluster.sh sched list, sched mode). Set container-host limits (\--max-hosts).  
3. Write the scale-down procedure: how an empty container host is found and deleted.  
4. Write the provider runbook: add a laptop, remove a laptop, onboard a tenant, recover after a laptop is lost.

**Phase 5: acceptance test** (whole team)

1. Your group member acts as a new customer, using only your catalog and the portal: sign up (you create the tenant), run a container, reach it from campus, read the usage and the invoice.  
2. Done when (D2): the test passes without you touching the customer's tenant. Fix what fails and note it in the team log.

## **Part 2: build on your own cloud**

In Part 2 you are your own customer. The PaaS runs in a normal tenant, with a tenant account, and uses only the cloud API and the container service API.

**Phase 6: the PaaS**

1. A deploy API or CLI with at least: deploy \<app\> \<image\>, scale \<app\> \<n\>, logs \<app\>, env \<app\> KEY=VALUE, delete \<app\>, list.  
2. Each app gets a router container (nginx) in front of its replicas and one campus URL.  
3. Replicas are spread over different container hosts, and the hosts over different laptops.  
4. An Ansible playbook (or vdc.py plus a script) builds the PaaS from an empty tenant.  
5. Set up the runner and the infrastructure pipeline (see CI/CD below).  
6. Done when (D3): a teammate who didn't write it deploys a sample app with your CLI and opens it from campus.

**Phase 7: the SaaS and elasticity**

1. Deploy the SaaS application on your PaaS, using only the PaaS CLI. Two customers sign up, and neither can see the other's data.  
2. Set up the application pipeline (see CI/CD below). From then on, the SaaS reaches production only through it.  
3. Scaling loop: measure requests per second at the router; scale replicas up past a threshold and down when it falls. Container hosts follow through the container service; empty hosts get removed by your scale-down procedure.  
4. Metering: app-hours and requests per PaaS app, and usage per SaaS customer, as vdc\_meter.py command metrics.  
5. Run a load test (for example hey or ab from a campus PC). Record the request rate, replica count and container-host count over time.  
6. Done when (D4): you have one graph showing scale up and scale down, and a usage report at all three levels.

**Phase 8: demo.** See the section below.

**Phase 9: report.** See the report structure below.

## **CI/CD**

A push to the SaaS repo must reach production without anyone typing a deploy command. The pipelines run the same tools as the iac-lab examples (vdc.py, the Ansible playbooks, inventory.py), the same way: as a tenant, through the cloud API. The PaaS deploy owners build them in Phases 6 and 7\.

**Setup**

* **Git and runner:** GitHub or the campus GitLab, with one self-hosted runner (GitHub Actions runner or GitLab Runner) on a campus PC outside the cluster. That is where the iac-lab examples run from: the cloud API at VDC\_API, and the guests on their own SSH ports on \<lab-pc\> (from GET /tenant/access), user alpine, root through doas.  
* **Tools on the runner:** Docker, ansible-core with the collections from requirements.yml (ansible-galaxy collection install \-r requirements.yml), Python for vdc.py and inventory.py, and curl.  
* **Images:** built on the runner and pushed to your git host's registry (GHCR or GitLab's), tagged with the commit SHA. Container hosts pull them through the tenant's internet access, so the tenant's internet switch stays on.  
* **Secrets:** a separate tenant account for the pipeline. Its VDC\_USER and VDC\_PASS go into the repository's secrets; the pipeline logs in on every run, as iac-lab does, because a token lasts only 8 hours. The private key of the tenant SSH key and the registry login go there too.  
* **Generated passwords:** ex3 makes its database passwords on the first run and keeps them in .secrets/, which is not in git. A fresh checkout on the runner would make new ones and break the database logins. Keep those files in the repository's secrets and write them into .secrets/ before every run.  
* **Your PaaS must support it:** deploy on an existing app with a new image replaces the replicas one at a time (a rolling update), so the app stays up.

**Application pipeline** (SaaS repo, on every push to main)

1. Test: lint and unit tests. A failure stops the pipeline.  
2. Build and push the image saas:\<commit-sha\>.  
3. Deploy to staging (deploy saas-staging saas:\<sha\>) and run a smoke test: curl the health URL and one real page.  
4. Deploy to production (deploy saas saas:\<sha\>) as a rolling update.  
5. If the production smoke test fails, deploy the previous tag again (rollback).

**Infrastructure pipeline** (PaaS and IaC repo; declarative only)

1. On a pull request: vdc.py plan for tenant.yaml, and ansible-playbook site.yml \--check \--diff (the read-only API tasks run in check mode too, so the plan shows real changes). The output goes on the pull request.  
2. On merge to main: vdc.py apply, then ansible-playbook site.yml.  
3. Idempotence check: vdc.py plan must show nothing left to do, and a second playbook run must report changed=0. Otherwise the pipeline fails.  
4. The imperative bash scripts (imperative.sh, all.sh) never go in a pipeline: they fail on a second run by design.

## **Deliverables**

There are five deliverables. Submit each one by the end of its phase, in the team repo, with the evidence listed.

| \# | Due | Deliverable | Evidence |
| :---- | :---- | :---- | :---- |
| D1 | Phase 2 | Provider infrastructure | hubctl nodes with every laptop's spokes Ready; /docs and the portal opened from a campus PC outside the cluster; host-ID and address plan |
| D2 | Phase 5 | Provider service | service catalog (flavors, prices, quotas); container service working; meter report; acceptance test passed; provider runbook |
| D3 | Phase 6 | PaaS | deploy, scale, logs, env and delete through your CLI or API; IaC that rebuilds the PaaS from an empty tenant; a second run changes nothing |
| D4 | Phase 7 | SaaS, elasticity, metering | SaaS on the PaaS with two separate customers; load-test graph of scale up and down; usage reports at three levels (VM-hours, container-hours, app requests); pipeline runs for one commit that reached production and one stopped by a failing test |
| D5 | Phases 8–9 | Demo and report | live demo from campus that survives the laptop pull; the final report |

The repo layout:

* provider/: cluster.conf changes, catalog, meter config, scheduler choice, runbook, team log  
* paas/: the PaaS code, its IaC, its pipeline file, a README on how to use it  
* saas/: the application, its deploy script for your PaaS and its pipeline file  
* evidence/: screenshots, command output, load-test data and graphs  
* report.pdf

## **Demo (Phase 8\)**

The demo runs for 30 minutes, from a campus PC that is not part of the cluster. Each role owner presents their own part.

1. **Provider (10 min):** the nodes, the catalog, a new tenant created live, a VM and a container from the portal, the meter and an invoice.  
2. **PaaS (5 min):** deploy a fresh app with your CLI and open its URL. Then push a one-line change to the SaaS and show it reach production through the pipeline.  
3. **SaaS (5 min):** two customers use the app at the same time; show that their data is kept apart.  
4. **Elasticity (5 min):** start the load test; show replicas and container hosts going up, then down after the load stops.  
5. **Laptop pull (5 min):** during step 3 or 4, the lecturer unplugs one spoke laptop, chosen on the spot. The SaaS must keep answering, or be back within 5 minutes using your runbook or a rerun of your IaC. Talk through what you see while you recover.

The hub host is never pulled. Saying "it's down because laptop 3 left" is not a recovery.

## **Report (Phase 9\)**

The report is at most 15 pages plus appendices, one PDF for the team.

1. **Architecture:** one diagram of the four layers on your laptops: which laptop hosts what, and which API each layer calls.  
2. **The five characteristics × the layers:** a table with a row per characteristic and a column per layer (IaaS/CaaS provider, PaaS, SaaS). Each cell says how you did it and points to the evidence file.  
3. **Service catalog and pricing:** what you sell, at what price, and why.  
4. **Elasticity:** your scaling rule, the load-test graph, and what limited you (spoke RAM, container hosts, the hub).  
5. **The laptop pull:** what broke, how you noticed, how you recovered, how long it took, what you would change.  
6. **Contribution ledger:** for each laptop, the VM-hours it hosted vs the VM-hours its owner's work used. Is the sharing fair?  
7. **Trust model:** every laptop has the cluster's join token and lab SSH key, and root on a laptop can see the tenant traffic of its spokes. What does that mean, and what would a real provider do instead?  
8. **Single points of failure:** the hub, the hub host, the switch. Which one would you fix first, and how?  
9. **Individual sections:** one page per student on their role and their Part 2 work: what they built, what went wrong, what they learned.

Appendix: the team log.

## **Demo Timeline**

## 21/12/2026 \- 08.00 \- 11.00 Batch 1 22/12/2026 \- 08.00 \- 11.00 Batch 2

Register your group into batch in the [sheet](https://docs.google.com/spreadsheets/d/1Zbkws-96N99kipIQMkSlz4z6_H6jjuqP_0j3I7Sc7jw/edit?usp=sharing)

Preparation

- Each group member should upload the report to myITS Classroom  
- Servers should be prepared before demo session

Demo session

- Max 30 minutes

##  **Grading** 

| Part | Weight | Full marks when |
| :---- | :---- | :---- |
| D1 Provider infrastructure | 25% | every laptop joined; reachable from campus by the end of Phase 2 |
| D2 Provider service | 25% | acceptance test passed without help; runbook works when someone else follows it |
| D3 PaaS | 10% | rebuilds from an empty tenant; second run changes nothing |
| D4 SaaS, elasticity, metering | 20% | scales both ways on the graph; three levels of metering add up; a push reaches production through the pipeline |
| D5 Demo and report | 20% | survives the laptop pull; every characteristic has evidence at every layer |

## **Where to find help**

Read the kit's own documents first; most answers are there.

| Topic | Read |
| :---- | :---- |
| Setting up and running the cluster, adding PCs, troubleshooting | README.md in the kit |
| Starting after a reboot, PCs on other subnets | README-remote-autostart.md |
| Scheduler policies and modes | README-scheduler.md |
| The cloud API and tenant login | cloud/README.md, and /docs on the running API |
| Portal, meter, billing | README.md in vdc-portal |
| Container service | README.md in vdc-containers |
| IaC examples (vdc.py, Ansible, inventory from /tenant/access) | README.md in iac-lab |
| Architecture, CCRA, IaC | the course decks: architecture, CCRA, IaC, Geneve overlay |

Commands you will use often:

* ./cluster.sh list, ./cluster.sh hubctl nodes, ./cluster.sh hubctl vms  
* ./cluster.sh edge up, ./cluster.sh sched log  
* vdc\_meter.py \--check, \--once, \--report  
* GET /tenant/access for SSH ports, the jump-host command and a ready \~/.ssh/config

When something in the kit itself seems broken, write down the exact command, its output and the log file under logs/, and send it to your lecturer. Don't patch the kit.

[image1]: <data:image/png;base64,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>