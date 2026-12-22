"""Generate the final software-stage evidence from measured CSV output."""
from pathlib import Path
import shutil
import json
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "trial_validation"
DOC = ROOT / "docs"
ASSETS = ROOT / "firmware_assets"
DOC.mkdir(exist_ok=True)
ASSETS.mkdir(exist_ok=True)

q = pd.read_csv(OUT / "quantization_by_fold.csv")
r = pd.read_csv(OUT / "retention_by_fold.csv")
f = pd.read_csv(OUT / "fault_by_fold.csv")
s = pd.read_csv(OUT / "queue_stress.csv")
ret = r.groupby("slots", as_index=True).sum(numeric_only=True)
fault = f.groupby("gap_samples", as_index=True).sum(numeric_only=True)
four = ret.loc[4]
total = int(four.total_collisions)
n = int(q.clips.sum())
pct = lambda a, b: f"{100*a/b:.2f}%"
live = json.loads((OUT / "live_validation.json").read_text())
assert live["input_mismatches"] == live["score_mismatches"] == 0
assert n == 594 and total == 139 and len(q) == 5
assert int(s.iloc[0].dropped) == 0 and int(s.input_mismatches.sum()) == 0

plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})
colors = {"latest":"#738398","peak":"#C17C34","fp32":"#1476A8","int8":"#16836E","ideal":"#303844"}
fig, ax = plt.subplots(figsize=(8, 4.6))
for key, label in [("latest","Most recent"),("peak","Largest torque change"),
                   ("fp32","FP32 neural network"),("int8","INT8 neural network"),("ideal","Oracle ceiling")]:
    ax.plot(ret.index, ret[key]/ret.total_collisions*100, marker="o",
            linestyle="--" if key=="ideal" else "-", label=label, color=colors[key])
ax.set(xlabel="Recording slots per 20-clip replay batch",ylabel="Collision clips retained (%)",title="Trial-separated incident retention")
ax.set_xticks(ret.index)
ax.set_ylim(0,105)
ax.grid(axis="y",alpha=.2)
ax.legend(loc="lower right",frameon=False,fontsize=9)
fig.tight_layout()
fig.savefig(DOC/"trial_retention.png", dpi=200)
plt.close(fig)

fig, ax = plt.subplots(figsize=(8,4))
ax.plot(fault.index,fault.retained/fault.total_collisions*100,marker="o",color=colors["int8"])
ax.set(xlabel="Missing consecutive samples per affected clip",ylabel="Collision clips retained (%)",
       title="INT8 retention with constructed input gaps")
ax.set_xticks(fault.index)
ax.set_ylim(0,100)
ax.grid(axis="y",alpha=.2)
fig.tight_layout()
fig.savefig(DOC/"trial_faults.png",dpi=200)
plt.close(fig)

fig, ax = plt.subplots(figsize=(8,4))
ax.plot(s.pause_ticks, s.retained_collisions/s.collisions*100, marker="o",color=colors["int8"],label="Collision retention")
ax.plot(s.pause_ticks, s.dropped/s.clips*100, marker="s",color=colors["peak"],label="Input clips dropped")
ax.set(xlabel="Simulated consumer pause (ticks per batch)",ylabel="Percentage (%)",title="C++ bounded-queue overload simulation")
ax.set_xticks(s.pause_ticks)
ax.set_ylim(0,100)
ax.grid(axis="y",alpha=.2)
ax.legend(frameon=False)
fig.tight_layout()
fig.savefig(DOC/"queue_overload.png",dpi=200)
plt.close(fig)

for file in ("model_data.h","model_config.h","model_int8.tflite","info.json"):
    shutil.copyfile(OUT/"board_fixture"/file, ASSETS/file)

lines = [
    "# Software validation results",
    "",
    "## Trial-separated evaluation",
    "",
    "The trial-separated benchmark uses 594 clips (297 annotated contact events and 297 reference no-contact windows) from ten source trials (five collision and five intentional-contact trials). No-contact examples were selected away from annotated events. Five folds each held out one trial of each event type, and the scaler and model were fitted only on the other eight trials. This is a pilot on the same robot and acquisition setup.",
    "",
    f"- FP32 accuracy — **{pct(q.fp32_correct.sum(), n)}** ({q.fp32_correct.sum()}/{n})",
    f"- Actual INT8 accuracy — **{pct(q.int8_correct.sum(), n)}** ({q.int8_correct.sum()}/{n})",
    f"- Changed class predictions — **{q.changed_predictions.sum()}** of {n}",
    f"- Model file sizes — FP32 {q.fp32_bytes.min()}–{q.fp32_bytes.max()} bytes. INT8 {q.int8_bytes.min()}–{q.int8_bytes.max()} bytes.",
    "- This tiny INT8 model file is larger because the conversion adds quantization metadata. Board RAM and speed still require measurement.",
    "",
    "## Collision evidence retained",
    "",
    "Every policy saw the same shuffled held-out clips within each fold. At four slots, the result was as follows.",
    "",
    "| Method | Collision clips kept | Retention |",
    "|---|---:|---:|",
]
for key, label in [("latest","Most recent"),("peak","Largest torque change"),("fp32","FP32"),("int8","INT8"),("ideal","Oracle ceiling")]:
    lines.append(f"| {label} | {int(four[key])}/{total} | {pct(four[key], total)} |")
lines += [
    "",
    f"Quantization lost {int(four.lost_after_quantization)} previously saved collisions and recovered {int(four.recovered_after_quantization)} others. Overall retention changed by {100*(four.int8-four.fp32)/total:.2f} percentage points. The model can change the identity of retained records even when aggregate accuracy barely changes.",
    "",
    "![Paired retention curves](docs/trial_retention.png)",
    "",
    "## Missing-data stress test",
    "",
    "A seeded 20% sample of each held-out fold (117 clips in total) was degraded with a contiguous sample gap. Missing values were replaced with the last available sample. Each gap length used the same selected clips and starting positions.",
    "",
    "| Gap (samples) | INT8 collisions saved | Retention |",
    "|---:|---:|---:|",
]
for gap,row in fault.iterrows():
    lines.append(f"| {gap} | {int(row.retained)}/{int(row.total_collisions)} | {pct(row.retained,row.total_collisions)} |")
lines += [
    "",
    "![Gap test](docs/trial_faults.png)",
    "",
    "## C++ host validation",
    "",
    "The C++ feature implementation agreed with the original Python feature calculation on all 8,593 preliminary clips within the stated tolerance. For the predetermined first trial fold, the integrated replay also matched all 580 quantized input values (116 clips × 5 features) and preserved the same 24 clip IDs as Python. Every retained 1,024-sample payload was checked byte for byte.",
    "",
    "The bounded queue holds four clips and drops new arrivals when full. The consumer pause is a simulated delay, measured in abstract replay ticks. The scores were computed using real INT8 inference in TensorFlow Lite on the laptop before replay.",
    "",
    "| Pause (ticks) | Dropped input clips | Collision clips retained | Peak queue depth |",
    "|---:|---:|---:|---:|",
]
for _,row in s.iterrows():
    lines.append(f"| {int(row.pause_ticks)} | {int(row.dropped)}/{int(row.clips)} | {int(row.retained_collisions)}/{int(row.collisions)} | {int(row.peak_depth)} |")
lines += [
    "",
    "![Queue stress](docs/queue_overload.png)",
    "",
    f"Host C++ recorder object size is {int(s.iloc[0].recorder_bytes):,} bytes and queue object size is {int(s.iloc[0].queue_bytes):,} bytes. This excludes temporary clips, model workspace and operating-system overhead. It is not a total ESP32 RAM measurement.",
    "",
    "## Live host integration",
    "",
    f"The live replay sent {live['live_inference_requests']} feature requests from C++ to the actual INT8 runtime and verified zero input or score mismatches. The recorder then stored the same {live['retained_payloads_verified']} complete recordings as the offline reference, with all payload bytes verified. The protocol exercises the complete host pipeline without supplying event labels to its decision logic.",
    "",
    "All five converted INT8 models were also inspected. Their runtime tensor types are INT8 and INT32, with no floating-point tensors.",
    "",
    "## Boundaries and remaining board work",
    "",
    "- The event timestamps define the supplied windows. These experiments evaluate retention of previously identified clips; continuous event triggering needs separate verification.",
    "- Only joint 1 was used. No-contact labels are inferred from distance to annotated events. The ten grouped trials are a pilot, with unknown generalization to other robots, tasks and operating conditions.",
    "- The earlier 28,641-clip pre-cut dataset results remain exploratory. Related examples may cross its row-based split.",
    "- All five neural-network fits reached their fixed 500-iteration limit. The exact trained models were kept for the paired conversion comparison.",
    "- Inference median/p95 measurements in the per-fold CSV are host-only invocation times. They exclude preprocessing, input transfer, scheduling and record storage.",
    "- The reusable C++ recorder and preprocessing run on the host, with fresh INT8 inference via a tested host subprocess protocol. Actual on-device INT8 inference, ESP-IDF/FreeRTOS integration, serial framing, peak RAM, flash, deadline testing and physical validation remain the next stage.",
    "",
    "## Reproducibility",
    "",
    "Per-fold CSV files and the selected deployment fixture are generated in results/trial_validation. The selected model is fold 1, fixed in advance for development. It is not a selection based on which fold scored highest.",
    "",
    "Data and original methods: [prepared KUKA data](https://zenodo.org/records/6461868), [raw collision data](https://zenodo.org/records/21927431), [raw intentional contact data](https://zenodo.org/records/21941203), and [reference paper](https://doi.org/10.1109/TASE.2020.2997094)."
]
(ROOT/"SOFTWARE_RESULTS.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
print("Software report and three figures generated.")
print(f"FP32 {pct(q.fp32_correct.sum(),n)} | INT8 {pct(q.int8_correct.sum(),n)}")
print(f"4-slot INT8 {int(four.int8)}/{total} | FP32 {int(four.fp32)}/{total}")

