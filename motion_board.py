"""Verify the deployed recognizer with fixed clips or view live trigger predictions."""

import argparse
import json
import math
import statistics
import struct
import time
from datetime import datetime
from pathlib import Path

import serial
from serial.tools.list_ports import comports

from edge_transport import CLIP, ERROR, SCORE, Client

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "motion"
LABELS = ("normal", "tap", "vibration")
ERRORS = (
    "sensor_errors",
    "sensor_overflows",
    "bad_frames",
    "rx_drops",
    "storage_errors",
    "storage_drops",
    "upload_errors",
    "missing_samples",
    "inference_errors",
    "inference_queue_drops",
)


def decode(data):
    event, us, arena, size = struct.unpack_from("<IIII", data)
    if size not in (5, 8) or len(data) != 16 + size + 3:
        raise ValueError("Unexpected score shape")
    inp = list(struct.unpack_from(f"<{size}b", data, 16))
    scores = list(struct.unpack_from("<3b", data, 16 + size))
    choice = scores.index(max(scores))
    return dict(
        id=event,
        processing_us=us,
        arena_bytes=arena,
        inputs=inp,
        scores=scores,
        prediction=choice,
        label=LABELS[choice],
    )


def verify(client):
    cases = json.loads((OUT / "test_cases.json").read_text())
    clips = (OUT / "test_clips.f32").read_bytes()
    if not cases or len(clips) != 4096 * len(cases):
        raise ValueError("Missing or truncated verification set")
    before = client.stats()
    results = []
    client.mode(0, 2)
    try:
        for i, case in enumerate(cases):
            packet = struct.pack("<I", case["id"]) + clips[4096 * i : 4096 * (i + 1)]
            scores = [
                decode(b) for k, _, b in client.request(CLIP, packet, timeout=8) if k == SCORE
            ]
            if len(scores) != 1 or scores[0]["id"] != case["id"]:
                raise ValueError("Score ID mismatch")
            r = scores[0]
            r.update(
                actual=case["target"],
                kind=case["kind"],
                file=case["file"],
                input_match=(r["inputs"] == case["host_input"]),
                label_match=(r["prediction"] == case["host_prediction"]),
                largest_score_delta=max(abs(x - y) for x, y in zip(r["scores"], case["scores"])),
            )
            results.append(r)
        after = client.stats()
    finally:
        client.mode(0)
    errors = {k: after[k] - before[k] for k in ERRORS}
    times = sorted(r["processing_us"] for r in results)
    count = len(results)
    confusion = [[0] * 3 for _ in range(3)]
    for r in results:
        confusion[r["actual"]][r["prediction"]] += 1
    info = dict(
        clips=count,
        correct=sum(r["prediction"] == r["actual"] for r in results),
        labels=LABELS,
        confusion=confusion,
        median_us=statistics.median(times),
        p95_us=times[math.ceil(0.95 * count) - 1],
        max_us=max(times),
        peak_arena_used_bytes=max(r["arena_bytes"] for r in results),
        allocated_bytes=after["arena_allocated"],
        inference_delta=after["inferred"] - before["inferred"],
        flash_writes=after["committed"] - before["committed"],
        exact_inputs=sum(r["input_match"] for r in results),
        matching_predictions=sum(r["label_match"] for r in results),
        exact_score_vectors=sum(r["largest_score_delta"] == 0 for r in results),
        max_score_delta=max(r["largest_score_delta"] for r in results),
        errors=errors,
        rejected_frames=client.parser.rejected,
    )
    print(json.dumps(info, indent=2))
    (OUT / "board_test.json").write_text(json.dumps(dict(info, records=results), indent=2))
    if (
        any(errors.values())
        or client.parser.rejected
        or info["flash_writes"] != 0
        or any(
            info[k] != count for k in ("inference_delta", "matching_predictions", "exact_inputs")
        )
    ):
        raise RuntimeError("Device and reference checks need review")


def live(client, seconds):
    before = client.stats()
    events = []
    client.mode(3, 2)
    start = time.monotonic()
    print("Live MPU6050 mode. Allow 2 s to settle and 4 s after each event.", flush=True)
    try:
        while not seconds or time.monotonic() - start < seconds:
            try:
                kind, _, payload = client.read(timeout=0.35)
            except TimeoutError:
                continue
            if kind == ERROR:
                raise RuntimeError(payload.decode("ascii", errors="replace"))
            if kind != SCORE:
                continue
            r = decode(payload)
            r["received_s"] = round(time.monotonic() - start, 3)
            events.append(r)
            print(
                f"At sample {r['id']}: {r['label']} ({r['processing_us'] / 1000:.2f} ms processing)",
                flush=True,
            )
    except KeyboardInterrupt:
        pass
    finally:
        client.mode(0)
        time.sleep(0.3)
        after = client.stats()
        delta = {
            k: after[k] - before[k]
            for k in (*ERRORS, "abandoned_windows", "detected", "inferred", "committed")
        }
        report = dict(
            seconds=round(time.monotonic() - start, 3),
            events=events,
            delta=delta,
            rejected_frames=client.parser.rejected,
        )
        name = OUT / datetime.now().strftime("live_%Y%m%d_%H%M%S.json")
        name.write_text(json.dumps(report, indent=2))
        print(json.dumps(delta), name)
        if any(delta[k] for k in ERRORS) or client.parser.rejected:
            raise RuntimeError("Live sensor or recorder errors. Inspect the log.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["verify", "live", "arm", "idle", "stats"])
    p.add_argument("--port")
    p.add_argument("--seconds", type=int, default=30, help="Live duration. Zero runs until Ctrl+C.")
    a = p.parse_args()
    if a.seconds < 0:
        p.error("Duration cannot be negative")
    ports = [d.device for d in comports() if (d.vid, d.pid) == (0x1A86, 0x55D3)]
    if not a.port and len(ports) != 1:
        p.error("Connect a single CH343 USB-UART board or specify --port")
    port = serial.Serial(baudrate=115200, timeout=0.05, write_timeout=3)
    port.port = a.port or ports[0]
    port.rts = port.dtr = False
    OUT.mkdir(parents=True, exist_ok=True)
    with port:
        time.sleep(1.5)
        port.reset_input_buffer()
        client = Client(port)
        client.stats()
        if a.action == "verify":
            verify(client)
        elif a.action == "live":
            live(client, a.seconds)
        else:
            if a.action == "arm":
                client.mode(3, 2)
                time.sleep(0.6)
            if a.action == "idle":
                client.mode(0)
            print(json.dumps(client.stats(), indent=2))


if __name__ == "__main__":
    main()
