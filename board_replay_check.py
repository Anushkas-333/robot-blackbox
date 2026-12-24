"""Replay one recorded trial on an ESP32, then verify storage across a reset."""
import argparse
import csv
import hashlib
import json
import struct
import time
from pathlib import Path

import blackbox_client as bench
from edge_transport import ACK, CONFIRM, DUMP, INVENTORY, Client, Inbox, parse_record


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def expected_triggers(raw):
    # Independent implementation of the frozen detector on uninterrupted data.
    samples = memoryview(raw).cast("f")
    start = None
    ready = 256
    noise = 0.0
    for i in range(8, len(samples)):
        change = abs(samples[i] - samples[i-8])
        if i >= ready and start is None and change >= max(.35, 8*noise):
            start = i
            ready = i + 1000
        if start is None:
            noise += .002 * (change-noise)
        elif i == start + 767:
            yield start
            start = None


def peek(client):
    kind, _, data = client.request(DUMP, struct.pack("<I", 2),
                                  terminal=(ACK, INVENTORY), timeout=15)[-1]
    if kind == ACK:
        return None
    parse_record(data)
    return data


def run(args, port, out):
    raw = args.path.read_bytes()[:4000*args.seconds]
    check(len(raw) == 4000*args.seconds, "Trial shorter than requested duration")
    expected = list(expected_triggers(raw))
    check(expected, "Choose a segment with complete events")
    client = Client(port)
    check(peek(client) is None, "Outstanding records found. Fetch those before a new run.")
    before = client.stats()
    bench.OUT = out
    print(f"Streaming {args.seconds} seconds. Expect {len(expected)} completed windows. Wait for the next instruction.", flush=True)
    bench.stream(client, args.path, args.seconds, args.load, True, args.cnn)
    summary = json.loads(next(out.glob("stream_*.json")).read_text())
    counters = ("bad_frames", "rx_drops", "missing_samples", "detected", "inferred",
                "inference_errors", "storage_drops", "committed", "storage_errors",
                "upload_errors", "inference_queue_drops")
    delta = {k: summary["stats"][k]-before[k] for k in counters}
    first = peek(client)
    check(first is not None, "No committed record to verify")
    (out / "before_reset.rbx").write_bytes(first)
    if args.reset or args.manual_reset:
        if args.manual_reset:
            print(f"{delta['committed']} records committed to flash. USB must stay connected.")
            input("Tap RESET (RST or EN) once on the ESP32, then press Enter here. ")
        else:
            port.rts = True
            time.sleep(.15)
            port.rts = False
        time.sleep(2)
        boot = port.read(port.in_waiting)
        (out / "reset_boot.log").write_bytes(boot)
        client = Client(port)
        after = client.stats()
        (out / "after_reset.json").write_text(json.dumps(after, indent=2))
        check(after["received"] == 1 and after["committed"] == 0, "Reset not confirmed")
        check(peek(client) == first, "First pending record changed across reset")
    inbox = Inbox(Path("results/board/inbox"), args.device)
    saved = []
    for _ in range(128):
        data = peek(client)
        if data is None:
            break
        meta, wave = parse_record(data)
        i = meta["id"]
        check(i in expected and wave == raw[4*(i-256):4*(i+768)], "Unexpected trigger or waveform")
        check(meta["sample_rate"] == 1000 and meta["source"] == "torque", "Incorrect source")
        check(meta["priority_model"] == ("CNN INT8" if args.cnn else "five-feature INT8"), "Model mismatch")
        path, _ = inbox.store(data)
        check(path.read_bytes() == data, "Saved bytes differ")
        client.request(CONFIRM, struct.pack("<I", meta["sequence"]))
        saved.append(meta)
        print("Verified", meta["sequence"], "sample", i, "score", meta["score"], flush=True)
    check(peek(client) is None, "More records pending")
    with next(out.glob("*timing.csv")).open() as f:
        timings = list(csv.DictReader(f))
    clean = all(delta[k] == (len(expected) if k in ("detected", "inferred", "committed") else 0)
                for k in counters)
    checks = dict(
        transport=summary["blocks_sent"] == summary["blocks_acknowledged"] and not summary["transport_errors"],
        counters=clean,
        reports=[int(t["trigger_sample"]) for t in timings] == expected,
        waveforms=sorted(r["id"] for r in saved) == expected,
        priority_order=saved == sorted(saved, key=lambda r: (-r["score"], r["sequence"])))
    result = dict(device=args.device, checks=checks, reset_after_commit=args.reset or args.manual_reset, manual_reset=args.manual_reset, expected=expected,
                  source=str(args.path), sha256=hashlib.sha256(raw).hexdigest(),
                  before=before, delta=delta, records=saved)
    (out / "audit.json").write_text(json.dumps(result, indent=2))
    print(checks, flush=True)
    check(all(checks.values()), "Bench checks failed. See audit.json")


if __name__ == "__main__":
    import serial
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", required=True)
    p.add_argument("--device", default="esp32s3")
    p.add_argument("--path", type=Path, default=Path("results/board/collision-03-15-12-53.f32"))
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--load", type=int, choices=[0, 25, 50, 75], default=0)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--manual-reset", action="store_true", help="Pause for you to tap RESET while USB stays connected")
    group.add_argument("--reset", action="store_true", help="Pulse RTS after the replay, before downloading")
    p.add_argument("--build-label", help="Display label for this installed build")
    p.add_argument("--installed-build", help="Verified build receipt for the firmware on this board")
    p.add_argument("--cnn", action="store_true")
    args = p.parse_args()
    check(args.seconds > 0, "Supply a positive duration")
    out = bench.OUT / time.strftime("replay_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    if args.installed_build:
        receipt = json.loads(Path(args.installed_build).read_text(encoding="utf-8-sig"))
        name = "IRAM" if receipt.get("uart_isr_iram") else "Original"
        if args.build_label:
            name = args.build_label
        stamp = dict(build=name,sha256=receipt["sha256"])
        (out / "build.json").write_text(json.dumps(stamp,indent=2))
    print(out, flush=True)
    port = serial.Serial(baudrate=115200, timeout=.05, write_timeout=3)
    port.port = args.port
    port.dtr = port.rts = False
    with port:
        time.sleep(1.5)
        port.reset_input_buffer()
        run(args, port, out)
