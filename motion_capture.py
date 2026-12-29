"""Local MPU6050 session capture. Keep diagnostics and labeled recordings separate."""

import csv
import json
import math
import statistics
import struct
import time
from datetime import datetime
from pathlib import Path

import serial
from serial.tools.list_ports import comports

from edge_transport import RAW_MOTION, Client

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "motion"
LOG = ROOT / "results" / "motion_sessions"
LABELS = ("normal", "tap", "vibration")
COLUMNS = ("sample_index", "ax_g", "ay_g", "az_g", "magnitude_g")
COUNTERS = ("sensor_overflows", "sensor_errors", "bad_frames", "rx_drops")
CUES = (3, 10, 17, 24)


def trigger_points(mag):
    """Mirror the deployed trigger and the trainer. Return complete windows only."""
    background = 0.0
    ready = 256
    hit = None
    hits = []
    for i in range(8, len(mag)):
        diff = abs(mag[i] - mag[i - 8])
        if i >= ready and hit is None and diff >= max(0.25, 5 * background):
            hit = i
            ready = i + 1000
        if hit is None:
            background += 0.002 * (diff - background)
        elif i == hit + 767:
            hits.append(hit)
            hit = None
    return hits


def inspect(rows, label, status):
    if label not in LABELS:
        raise ValueError("Unknown activity")
    if not rows:
        raise ValueError("No samples arrived. Check the wires with USB disconnected.")
    mag = [r[4] for r in rows]
    gaps = sum(b[0] != a[0] + 1 for a, b in zip(rows, rows[1:]))
    hits = trigger_points(mag)
    reasons = []
    if any(status["counters"].values()) or status["rejected"] or rows[0][0] != 0 or gaps:
        reasons.append("A sensor or serial error occurred. Retry this session.")
    if not 5700 <= len(rows) <= 6300 or not 190 <= status["steady_host_samples_s"] <= 210:
        reasons.append("The stream did not stay near 200 samples per second.")
    if not all(math.isfinite(x) for r in rows for x in r):
        reasons.append("Invalid number in signal.")
    if any(abs(x) >= 7.999 for r in rows for x in r[1:4]):
        reasons.append("Sensor range exceeded. Use gentler movement.")
    if not 0.8 < statistics.median(mag[:300]) < 1.2 or statistics.pstdev(mag) == 0:
        reasons.append("Check that the sensor is still and connected at the start.")
    if label != "normal" and not hits:
        reasons.append("No full event window. Check the mounting and match the on-screen cues.")
    return dict(
        status,
        label=label,
        samples=len(rows),
        first_index=rows[0][0],
        last_index=rows[-1][0],
        gaps=gaps,
        mean_g=statistics.mean(mag),
        stdev_g=statistics.pstdev(mag),
        min_g=min(mag),
        max_g=max(mag),
        triggers=hits,
        windows=len(rows) // 1024 if label == "normal" else len(hits),
        problems=reasons,
    )


def counts():
    return {label: len(list((DATA / label).glob("*.csv"))) for label in LABELS}


def stage(rows, summary):
    """Keep a raw audit copy, even when a session fails a check."""
    LOG.mkdir(exist_ok=True, parents=True)
    base = LOG / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + "_" + summary["label"])
    with base.with_suffix(".csv").open("x", newline="") as out:
        w = csv.writer(out)
        w.writerow(COLUMNS)
        w.writerows(rows)
    with base.with_suffix(".json").open("x", encoding="utf-8") as out:
        json.dump(summary, out, indent=2)
    return base


def accept(base):
    info = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
    if info["label"] not in LABELS or info["problems"] or info.get("saved"):
        raise ValueError("Check the session report before saving.")
    folder = DATA / info["label"]
    folder.mkdir(parents=True, exist_ok=True)
    source = base.with_suffix(".csv").read_bytes()
    if any(f.read_bytes() == source for f in folder.glob("*.csv")):
        raise ValueError("This session was already saved.")
    index = 1
    while (folder / f"session{index:02d}.csv").exists():
        index += 1
    path = folder / f"session{index:02d}.csv"
    with path.open("xb") as out:
        out.write(source)
    info["saved"] = str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    base.with_suffix(".json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return path


def record(label, progress, stop):
    ports = [p.device for p in comports() if (p.vid, p.pid) == (0x1A86, 0x55D3)]
    if len(ports) != 1:
        raise ValueError("Connect one ESP32-S3 using its UART USB port, then retry.")
    port = serial.Serial(baudrate=115200, timeout=0.05, write_timeout=3)
    port.port = ports[0]
    port.dtr = port.rts = False
    rows, packets = [], []
    with port:
        time.sleep(1.5)
        port.reset_input_buffer()
        client = Client(port)
        before = client.stats()
        if stop.is_set():
            raise ValueError("Cancelled. Nothing was labeled.")
        client.mode(2)
        try:
            opened = time.monotonic()
            while True:
                if stop.is_set():
                    raise ValueError("Cancelled. Nothing was labeled.")
                if time.monotonic() - opened > 34:
                    raise ValueError("The sensor stopped responding. Check USB and wiring.")
                try:
                    kind, _, payload = client.read(timeout=0.35)
                except TimeoutError:
                    if time.monotonic() - (packets[-1][0] if packets else opened) > 2:
                        raise ValueError(
                            "No sensor stream. Check the connections with USB unplugged."
                        )
                    continue
                if kind != RAW_MOTION:
                    continue
                if len(payload) < 10 or (len(payload) - 4) % 6:
                    raise ValueError("Unexpected motion packet. Retry this session.")
                (first,) = struct.unpack_from("<I", payload)
                for k, sample in enumerate(struct.iter_unpack("<hhh", payload[4:])):
                    x, y, z = (a / 4096.0 for a in sample)
                    rows.append((first + k, x, y, z, math.sqrt(x * x + y * y + z * z)))
                now = time.monotonic()
                packets.append((now, len(rows)))
                elapsed = now - packets[0][0]
                progress(elapsed, len(rows))
                if elapsed >= 30:
                    break
        finally:
            client.mode(0)
        time.sleep(0.10)
        after = client.stats()
    t0, n0 = next(p for p in packets if p[0] >= packets[0][0] + 1.0)
    if now <= t0:
        raise ValueError("No continuous sensor stream. Retry this session.")
    status = dict(
        seconds=elapsed,
        counters={k: after[k] - before[k] for k in COUNTERS},
        rejected=client.parser.rejected,
        steady_host_samples_s=(len(rows) - n0) / (now - t0),
        port=ports[0],
        cue_seconds=list(CUES),
        source="guided physical capture",
    )
    summary = inspect(rows, label, status)
    return stage(rows, summary), summary


def activity(totals):
    # Include a second normal trial after moving the sensor off the desk.
    sequence = [
        "normal",
        "normal",
        "tap",
        "vibration",
        "tap",
        "vibration",
        "normal",
        "tap",
        "vibration",
        "normal",
        "vibration",
        "tap",
        "normal",
        "tap",
        "vibration",
    ]
    done = dict(totals)
    for label in sequence:
        if not done[label]:
            return label, totals[label] + 1
        done[label] -= 1
    return None, 0


def cue(label, number, second):
    if label == "normal" and number <= 2:
        return "Keep still", "Hands off the desk and mounting surface.", False
    for i, start in enumerate(CUES, 1):
        if second < start:
            return "Rest", f"Next cue in {math.ceil(start - second)} s", False
        if second < start + (1.35 if label == "tap" else 2.0):
            return {
                "normal": ("Slide slowly", "Move the support about 1 cm without bumping it."),
                "tap": (
                    "Tap once",
                    "One light fingertip tap on the support, away from the sensor.",
                ),
                "vibration": (
                    "Wiggle gently",
                    "Hold the edge and make small, quick up-and-down movements.",
                ),
            }[label] + (True,)
    return "Rest", "Leave the support still until the end.", False


def cue_matches(triggers, rate, cues=CUES):
    """Approximate matched cue count. Allow for USB packet time and human response."""
    return sum(any(-0.1 <= sample / rate - start <= 2.5 for sample in triggers) for start in cues)


def review():
    """Read-only cross-check of accepted sessions using the recorded timing notes."""
    print("Saved:", counts())
    for report in sorted(LOG.glob("*.json")):
        meta = json.loads(report.read_text(encoding="utf-8"))
        if not meta.get("saved"):
            continue
        label = meta["label"]
        path = DATA / label / Path(meta["saved"].replace(chr(92), "/")).name
        if not path.exists() or path.read_bytes() != report.with_suffix(".csv").read_bytes():
            print(path.name, "check file against original capture")
            continue
        print(f"{label}/{path.name}  {meta['samples']} samples  {meta['windows']} windows", end="")
        if label != "normal":
            cues = meta["cue_seconds"]
            hits = cue_matches(meta["triggers"], meta["steady_host_samples_s"], cues)
            print(f"  {hits}/{len(cues)} cues matched", end="")
            if hits != len(cues) or hits != len(meta["triggers"]):
                print("  review activity timing", end="")
        elif meta["triggers"]:
            print("  review movement during normal activity", end="")
        print()


if __name__ == "__main__":
    review()
