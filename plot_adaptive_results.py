from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
summary=json.loads(Path("results/stream_adaptive/benchmark.json").read_text())
b=summary["slots"];r=summary["collision_retention_counts"];u=summary["collision_uplink_counts"]
fig,axes=plt.subplots(1,2,figsize=(11.5,4.7))
for p in ("latest","peak","int8","oracle"):
    axes[0].plot(b,np.array(r[p])*100/summary["trigger"]["collisions"],marker="o",label=p)
for p in ("fifo","peak","int8","oracle"):
    axes[1].plot(np.array(b)*4,u[p],marker="o",label=p)
axes[0].set(xlabel="Records per 20 arrivals",ylabel="All annotated collisions retained (%)",title="Constructed mixed replay")
axes[1].set(xlabel="Payload KiB per held-out pair",ylabel="Collision records sent across five pairs",title="Priority upload comparison")
for ax in axes:ax.grid(alpha=.25);ax.legend()
fig.tight_layout();fig.savefig("docs/adaptive_benchmarks.png",dpi=160)
