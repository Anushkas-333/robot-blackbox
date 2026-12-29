"""Post-restart and load checks. Never acknowledge, erase or create journal records."""

import json
import statistics
import struct
import time
from pathlib import Path

import serial

from edge_transport import ACK, CLIP, DUMP, INVENTORY, LOAD, SCORE, Client, parse_record
from motion_board import ERRORS, OUT, ROOT, decode

CHECK = ROOT / "results" / "release_checks"


def journal(path):
    blob = Path(path).read_bytes()
    if len(blob) != 1048576:
        raise ValueError("Expected the 1 MiB incident partition")
    found = {}
    for i in range(0, len(blob), 8192):
        rec = blob[i : i + 4160]
        if rec == b"\xff" * 4160:
            continue
        meta, clip = parse_record(rec)
        seq = meta["sequence"]
        if seq in found:
            raise ValueError("Duplicate sequence")
        found[seq] = (meta, clip, rec)
    return found


def score(c, i, clip):
    frames = c.request(CLIP, struct.pack("<I", i) + clip)
    reply = [decode(b) for k, _, b in frames if k == SCORE]
    if len(reply) != 1 or reply[0]["id"] != i:
        raise ValueError("Invalid score response")
    return reply[0]


def run(c):
    slots = journal(CHECK / "journal_before.bin")
    before = c.stats()
    oldest = min(k for k, (m, _, _) in slots.items() if not m["acknowledged"])
    msg = c.request(DUMP, struct.pack("<I", 0), terminal=(ACK, INVENTORY), timeout=10)[-1]
    assert msg[0] == INVENTORY and msg[2] == slots[oldest][2]
    cases = json.loads((OUT / "test_cases.json").read_text())
    payload = (OUT / "test_clips.f32").read_bytes()
    events = [x for f in OUT.glob("live_*.json") for x in json.loads(f.read_text())["events"]]
    matches = []
    results = []
    try:
        c.mode(0, 2)
        for seq, (m, clip, record) in sorted(slots.items()):
            if m["priority_model"] != "motion INT8":
                continue
            z = score(c, m["id"], clip)
            assert z["scores"][1] == m["score"]
            assert any(r["id"] == m["id"] and r["scores"] == z["scores"] for r in events)
            matches.append([seq, z["label"]])
            (CHECK / f"verified_{seq}.rbx").write_bytes(record)
        for load in [0, 75]:
            c.request(LOAD, struct.pack("<I", load))
            time.sleep(0.2)
            assert c.stats()["nominal_load_percent"] == load
            for model in (0, 1, 2):
                c.mode(0, model)
                if model != 2:
                    torque = (
                        ROOT / "results" / "trial_validation" / "board_fixture" / "raw_clips.f32"
                    ).read_bytes()[:4096]
                    frames = c.request(CLIP, struct.pack("<I", 0) + torque)
                    replies = [b for k, _, b in frames if k == SCORE]
                    size = 5 if model == 0 else 256
                    assert len(replies) == 1 and len(replies[0]) == 19 + size
                    assert struct.unpack_from("<I", replies[0], 12)[0] == size
            timings = []
            exact = 0
            for i, case in enumerate(cases):
                r = score(c, case["id"], payload[4096 * i : 4096 * (i + 1)])
                assert (
                    r["inputs"] == case["host_input"] and r["prediction"] == case["host_prediction"]
                )
                exact += r["scores"] == case["scores"]
                timings.append(r["processing_us"])
            results.append(
                dict(
                    nominal_load=load,
                    matched=len(timings),
                    exact=exact,
                    median_us=statistics.median(timings),
                    max_us=max(timings),
                )
            )
    finally:
        c.request(LOAD, struct.pack("<I", 0))
        c.mode(0)
    after = c.stats()
    counts = {k: after[k] - before[k] for k in (*ERRORS, "committed")}
    assert not any(counts.values()) and c.parser.rejected == 0
    summary = dict(
        records=len(slots),
        oldest_pending_restored=oldest,
        live_replays=matches,
        runs=results,
        counters=counts,
        mode_switches="torque, CNN, motion at both loads",
    )
    (CHECK / "validation.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--port", required=True)
    args = p.parse_args()
    port = serial.Serial(baudrate=115200, timeout=0.05, write_timeout=3)
    port.port = args.port
    port.dtr = port.rts = False
    with port:
        time.sleep(1.5)
        port.reset_input_buffer()
        run(Client(port))
