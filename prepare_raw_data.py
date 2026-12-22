from pathlib import Path
import subprocess
from scipy.io import loadmat
import numpy as np

root = Path("data/raw_data")
signals, labels, groups = [], [], []
rng = np.random.default_rng(42)

for label in ["collision", "contact"]:
    archive = next(root.glob(f"{label}-batch*.tar.zst"))

    destination = root / label
    destination.mkdir(exist_ok=True)

    members = subprocess.check_output(
        ["tar", "-tf", str(archive)], text=True
    ).splitlines()

    needed = [
        name for name in members
        if name.endswith(("JK_MsrExtTrq.mat", "JK_moments.mat"))
    ]

    subprocess.run([
        "tar", "-xf", str(archive),
        "-C", str(destination), *needed
    ], check=True)

    for path in sorted(destination.rglob("JK_moments.mat")):
        group = f"{label}-{path.parent.name}"

        events = loadmat(path)["JK_moments"].ravel().astype(int) - 1

        torque = loadmat(
            path.parent / "JK_MsrExtTrq.mat"
        )["MsrExtTrq"][1]

        valid = [
            e for e in events
            if e >= 256 and e + 768 <= len(torque)
        ]

        for e in valid:
            signals.append(torque[e-256:e+768])
            labels.append(label)
            groups.append(group)

        normal_starts = [
            s for s in range(0, len(torque)-1023, 1024)
            if np.all((events < s-1024) | (events >= s+2048))
        ]

        for s in rng.choice(
            normal_starts, len(valid), replace=False
        ):
            signals.append(torque[s:s+1024])
            labels.append("normal")
            groups.append(group)

        print(group, "events:", len(valid))

np.savez(
    "results/raw_trial_dataset.npz",
    signals=np.array(signals, dtype=np.float32),
    labels=np.array(labels),
    groups=np.array(groups)
)

print("Total recordings:", len(signals))
print("Independent trials:", len(set(groups)))