#!/usr/bin/env python3
"""D4 graph from the controller's CSV: request rate, replicas and container hosts over time.

    python3 plot.py scaler.csv saas evidence/elasticity/scaling.png
"""
import csv
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
from matplotlib.ticker import MaxNLocator           # noqa: E402

path, app, out = sys.argv[1], sys.argv[2], sys.argv[3]
rows = [r for r in csv.DictReader(open(path)) if r["app"] == app]
if not rows:
    sys.exit(f"no rows for {app} in {path}")
t0 = float(rows[0]["ts"])
t = [(float(r["ts"]) - t0) / 60 for r in rows]

fig, ax = plt.subplots(3, 1, sharex=True, figsize=(10, 7))
ax[0].plot(t, [float(r["rps"] or 0) for r in rows], lw=1, alpha=.35, label="measured")
ax[0].plot(t, [float(r["rps_smoothed"]) for r in rows], lw=2, label="smoothed")
ax[0].set_ylabel("requests/s")
ax[0].legend(loc="upper right")
ax[1].step(t, [int(r["desired"]) for r in rows], where="post", lw=1.5, ls="--", label="desired")
ax[1].step(t, [int(r["live"]) for r in rows], where="post", lw=2, label="running")
ax[1].set_ylabel("replicas")
ax[1].legend(loc="upper right")
ax[2].step(t, [int(r["container_hosts"]) for r in rows], where="post", lw=2)
ax[2].set_ylabel("container hosts")
ax[2].set_xlabel("minutes since start")
for a in ax[1:]:
    a.yaxis.set_major_locator(MaxNLocator(integer=True))
for a in ax:
    a.grid(alpha=.3)
prev = rows[0]["desired"]
for x, r in zip(t, rows):                            # a dotted line at every scaling decision
    if r["desired"] != prev:
        for a in ax:
            a.axvline(x, color="grey", ls=":", lw=1)
        prev = r["desired"]
fig.suptitle(f"Elasticity of {app}")
fig.tight_layout()
fig.savefig(out, dpi=150)
print("wrote", out)
