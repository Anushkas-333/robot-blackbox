"""Session-level split, replay of the MCU trigger and motion features."""

import csv
import hashlib
import json
from pathlib import Path

import numpy as np

LABELS = ("normal", "tap", "vibration")
N = 1024


def read_csv(path):
    with path.open() as f:
        if next(csv.reader(f)) != ["sample_index", "ax_g", "ay_g", "az_g", "magnitude_g"]:
            raise ValueError(f"Unexpected columns in {path}")
    a = np.loadtxt(path, delimiter=",", skiprows=1, ndmin=2)
    if len(a) < N or a.shape[1] != 5 or not np.isfinite(a).all():
        raise ValueError(f"Invalid capture {path}")
    if not np.array_equal(a[:, 0], np.arange(len(a))):
        raise ValueError(f"Sample index discontinuity in {path}")
    xyz = a[:, 1:4]
    if not np.allclose(np.linalg.norm(xyz, axis=1), a[:, 4], atol=1e-6):
        raise ValueError(f"Inconsistent magnitudes in {path}")
    x, y, z = xyz.astype(np.float32).T
    return np.sqrt(x * x + y * y + z * z), float(abs(xyz).max())


def clip_offsets(x, label):
    # Match edge/detector.hpp. Return the event position within each recording.
    background = 0.0
    ready, hit = 256, None
    offsets = []
    for i in range(8, len(x)):
        diff = float(abs(x[i] - x[i - 8]))
        if i >= ready and hit is None and diff >= max(0.25, 5 * background):
            hit, ready = i, i + 1000
        if hit is None:
            background += 0.002 * (diff - background)
        elif i == hit + 767:
            offsets.append((hit - 256, "trigger"))
            hit = None
    if label == "normal":
        # Retain normal movements that triggered the device. Fill the remaining
        # spans with non-overlapping 5.12 s background examples.
        first = 0
        for end, _ in offsets.copy() + [(len(x), "end")]:
            offsets.extend((i, "background") for i in range(first, end - N + 1, N))
            first = end + N
    return sorted(offsets)


def features(x, temporal):
    d = x.astype(np.float64)
    delta = np.abs(np.diff(d))
    if not temporal:
        return [d.mean(), d.std(), np.sqrt(np.mean(d * d)), np.ptp(d), delta.max()]
    # Onsets start at sample 256. Describe how quickly they rise and decay.
    # Ratios avoid making the classifier depend on the resting orientation.
    total = max(delta.sum(), 1.0e-9)
    energy = max(np.sum((d - d.mean()) ** 2), 1.0e-9)
    return [
        np.log1p(100 * d.std()),
        np.log1p(10 * delta.max()),
        (delta**2).sum() / energy,
        delta[240:305].sum() / total,
        delta[:224].sum() / total,
        delta[340:620].sum() / total,
        max(delta[i : i + 25].sum() for i in range(0, len(delta), 25)) / total,
        delta.max() / total,
    ]


def load(root, check_logs=True):
    root = Path(root)
    evidence = {}
    for report in Path("results/motion_sessions").glob("*.json") if check_logs else []:
        item = json.loads(report.read_text())
        if item.get("saved"):
            evidence[tuple(item["saved"].replace(chr(92), "/").split("/")[-2:])] = (report, item)
    rng = np.random.default_rng(2027)
    sessions, records, clips, seen = [], [], [], set()
    for target, label in enumerate(LABELS):
        files = sorted((root / label).glob("*.csv"))
        if len(files) < 5:
            raise ValueError(f"Need at least 5 separate {label} recordings")
        order = rng.permutation(len(files))
        held = max(1, len(files) // 5)
        validation = {int(idx): n % 4 for n, idx in enumerate(order[held:])}
        for idx, path in enumerate(files):
            signal, peak = read_csv(path)
            digest = hashlib.sha256(signal.tobytes()).hexdigest()
            if digest in seen and check_logs:
                raise ValueError(f"Duplicate waveform {path}")
            seen.add(digest)
            fold = validation.get(idx, -1)
            offsets = clip_offsets(signal, label)
            hits = [i + 256 for i, k in offsets if k == "trigger"]
            item = dict(
                file=path.as_posix(),
                label=label,
                test=fold < 0,
                dev_fold=fold,
                samples=len(signal),
                peak_axis_g=peak,
                windows=len(offsets),
                triggers=hits,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
            if check_logs:
                report, log = evidence[(label, path.name)]
                if (
                    report.with_suffix(".csv").read_bytes() != path.read_bytes()
                    or log["label"] != label
                    or log["samples"] != len(signal)
                    or log["problems"]
                    or log["rejected"]
                    or log["gaps"]
                    or any(log["counters"].values())
                    or peak >= 7.999
                    or log["triggers"] != hits
                ):
                    raise ValueError(f"Capture evidence mismatch {path}")
                rate = log["steady_host_samples_s"]
                item.update(
                    steady_hz=rate,
                    errors=log["counters"],
                    index_gaps=log["gaps"],
                    capture_log=report.as_posix(),
                )
                if label != "normal":
                    item["matched_cues"] = sum(
                        any(-0.1 <= t / rate - s <= 2.5 for t in hits) for s in log["cue_seconds"]
                    )
                    item["cues"] = len(log["cue_seconds"])
            if not offsets:
                raise ValueError(f"No usable windows in {path}")
            sessions.append(item)
            for start, kind in offsets:
                records.append(
                    dict(
                        id=len(records),
                        file=item["file"],
                        start=start,
                        kind=kind,
                        target=target,
                        fold=fold,
                    )
                )
                clips.append(signal[start : start + N])
    return sessions, records, np.array(clips, np.float32)


if __name__ == "__main__":
    groups, rows, clips = load(Path("data/motion"))
    for g in groups:
        print(
            g["file"],
            "test" if g["test"] else "development",
            g["samples"],
            g["windows"],
            g["triggers"],
        )
    print(sum(g["samples"] for g in groups), "samples", len(clips), "clips")
