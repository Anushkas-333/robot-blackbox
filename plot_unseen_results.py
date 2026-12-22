from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
d=json.loads(Path("results/unseen/summary.json").read_text())
fig,axes=plt.subplots(1,2,figsize=(11.5,4.4))
ax=axes[0]
vals=[100*d["collision_recall"],100*(d["matched"]-d["collision_found"])/(d["annotations"]-d["collisions"]),100*d["feature_accuracy"],100*d["cnn_accuracy"]]
bars=ax.bar(["Collision\ntrigger recall","Contact\ntrigger recall","Feature INT8\nclassification","CNN INT8\nclassification"],vals,color=["#20736a","#a96936","#20736a","#54768d"])
ax.set_ylim(0,105);ax.set_ylabel("Percent");ax.set_title(f"Frozen model: {d['trials']} unseen source trials")
ax.bar_label(bars,fmt="%.1f%%",padding=3);ax.grid(axis="y",alpha=.2)
ax=axes[1]
keys=["latest","fifo","peak","features","cnn","oracle"]
r=d["constructed_mixed_four_slot_retention"];u=d["constructed_mixed_20KiB_uplink"]
x=np.arange(len(keys))
ax.bar(x-.19,[r[k] for k in keys],.38,label="Four record slots per batch",color="#20736a")
ax.bar(x+.19,[u[k] for k in keys],.38,label="20 KiB per pair",color="#b18b58")
ax.set_xticks(x,["Latest","FIFO","Peak","Feature","CNN","Oracle"],rotation=25,ha="right")
ax.set_ylabel("Annotated collisions retained / delivered");ax.set_title("Constructed mixed backlogs");ax.legend(fontsize=8);ax.grid(axis="y",alpha=.2)
fig.tight_layout();fig.savefig("docs/unseen_results.png",dpi=160,bbox_inches="tight")
