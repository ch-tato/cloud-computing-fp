# Scale-down procedure: find and delete an empty container host

Container hosts are VMs of a tenant (`ctr-<tenant>-N`). A host stays after its containers are gone, so the next container starts at once. An empty host still uses VM-hours and spoke RAM, so remove it when load drops.

## 1. Find an empty host

A host is empty when its status is `ready` and it runs no container and no stack.

- In the portal, open **Container hosts**. An empty host has no containers listed.
- With the script, run as the tenant user. This only reports and deletes nothing.

  ```
  VDC_USER=<tenant user> python3 scale_down.py
  ```

  The script is [scale-down/scale_down.py](scale-down/scale_down.py). It prints one line per host:

  | Result | Meaning |
  |---|---|
  | `KEEP` | in use |
  | `WAIT` | empty, but not for long enough yet |
  | `DELETE` | empty and removable |
  | `SKIP` | skipped |

## 2. When a host may be deleted

- It runs no container and no stack.
- It has been empty for at least 120 seconds. A new host is empty for a moment before its first container lands.
- At least one ready host stays (`--keep 1`), so the next container starts at once.
- The newest hosts (highest number) go first.

## 3. Delete the host

- In the portal, open **Container hosts** and use the delete button on the empty host.
- With the script, add `--apply`:

  ```
  VDC_USER=<tenant user> python3 scale_down.py --apply
  ```

Both call `DELETE /addon/containers/hosts/<name>`. The container service refuses with 409 if anything still runs on the host, so no container is lost. A host in `error` (its setup failed) is deleted the same way.

## 4. Check

- `hubctl vms` no longer shows the `ctr-<tenant>-N` VM.
- `hubctl nodes` shows more free RAM on its spoke.
- The portal page **Container hosts** no longer lists the host.

## When to run it

Run it after a load test, when replicas have scaled down and hosts are empty, or on a schedule.
