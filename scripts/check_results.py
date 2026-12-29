"""Audit published benchmark tables with Python alone. Add --inference for LiteRT."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "docs" / "benchmarks"
ASSETS = ROOT / "firmware_assets"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def table(name):
    with (BENCH / name).open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def run_inference(data, inputs, expected):
    import numpy as np
    import tensorflow as tf

    interp = tf.lite.Interpreter(model_content=data, num_threads=1)
    interp.allocate_tensors()
    tin, tout = interp.get_input_details()[0], interp.get_output_details()[0]
    require(tin["dtype"] == tout["dtype"] == np.int8, "Expected int8 inputs/outputs")
    delta = 0
    for vector, ref in zip(inputs, expected):
        interp.set_tensor(tin["index"], np.array([vector], dtype=np.int8))
        interp.invoke()
        scores = interp.get_tensor(tout["index"])[0].astype(int)
        delta = max(delta, int(np.max(np.abs(scores - ref))))
        require(scores.argmax() == np.argmax(ref), "Predicted class changed")
    require(delta <= 1, f"INT8 runtime drift of {delta} steps")
    print(
        f"Interpreter: {len(expected)} board decisions reproduced, maximum score difference {delta}"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inference", action="store_true")
    args = p.parse_args()
    report = json.loads((BENCH / "motion_results.json").read_text())
    sessions = table("motion_sessions.csv")
    tests = table("motion_predictions.csv")
    split = {(r["class"], r["session"]): r for r in sessions}
    require(len(sessions) == len(split) == report["sessions"], "Duplicate or missing session")
    require(sum(int(r["samples"]) for r in sessions) == report["samples"], "Wrong sample count")
    for r in sessions:
        require(
            all(int(r[f]) == 0 for f in ("sample_gaps", "sensor_errors", "overflows")),
            "Stream error",
        )
    require(
        sum(int(r["windows"]) for r in sessions if r["split"] == "development")
        == report["train_windows"],
        "Development set mismatch",
    )
    require(
        sum(int(r["triggered_windows"]) for r in sessions)
        == report["firmware_preprocessing"]["triggered_windows"],
        "Trigger count mismatch",
    )
    labels = report["classes"]
    print(f"MPU6050: {len(sessions)} sessions, {report['samples']:,} samples")
    matrix = [[0] * len(labels) for _ in labels]
    inputs, expected = [], []
    require(len({r["id"] for r in tests}) == len(tests), "Duplicate test clip")
    for key, r in split.items():
        n = sum((t["actual"], t["session"]) == key for t in tests)
        require(
            n == (int(r["windows"]) if r["split"] == "test" else 0), f"Split mismatch for {key}"
        )
    for row in tests:
        require(split[row["actual"], row["session"]]["split"] == "test", "Non-test clip")
        q = [int(row[f"in_{i}"]) for i in range(8)]
        score = [int(row[f"{kind}_i8"]) for kind in labels]
        require(all(-128 <= v <= 127 for v in q + score), "Invalid INT8 value")
        pred = score.index(max(score))
        require(labels[pred] == row["predicted"], "Score/label mismatch")
        matrix[labels.index(row["actual"])][pred] += 1
        inputs.append(q)
        expected.append(score)
    require(matrix == report["int8_test"]["confusion"], "Confusion matrix mismatch")
    correct = sum(row[i] for i, row in enumerate(matrix))
    require(correct == report["int8_test"]["correct"], "Test total mismatch")
    time_us = median(int(r["processing_us"]) for r in tests)
    require(time_us == report["board"]["median_us"], "Processing time mismatch")
    print(f"Motion replay: {correct}/{len(tests)} correct, median {time_us / 1000:.3f} ms")
    live = report["live"]
    hits = 0
    for cue, event in zip(live["cues"], live["events"]):
        guess = labels[event["scores"].index(max(event["scores"]))]
        require(guess == event["label"] == cue["prediction"], "Live score/label mismatch")
        require(-0.35 <= event["id"] / 200 - cue["cue_s"] <= 3, "Live cue timing mismatch")
        hits += guess == cue["requested"]
    require(
        hits == live["correct"]
        and len(live["events"]) == len(live["cues"]) == live["delta"]["committed"],
        "Live counters mismatch",
    )
    print(
        f"Live trial: {hits}/{len(live['cues'])} labels matched, {live['delta']['committed']} saved"
    )
    loads = [r for r in table("load_results.csv") if r["build"] == "IRAM"]
    require({int(r["load"]) for r in loads} == {0, 25, 50, 75}, "Load settings missing")
    require(
        all(int(r["missing"]) == 0 and int(r["blocks"]) == int(r["acknowledged"]) for r in loads),
        "Replay gap",
    )
    print(f"UART after fix: {sum(int(r['samples']) for r in loads):,} samples, 0 observed gaps")
    model = (ASSETS / "motion_int8.tflite").read_bytes()
    header = (ASSETS / "motion_model.h").read_text()
    require(
        model == bytes(int(v, 16) for v in re.findall(r"0x([A-Fa-f0-9]{2})", header)),
        "Firmware header differs",
    )
    require(
        len(model) == report["model_bytes"]
        and hashlib.sha256(model).hexdigest() == report["sha256"],
        "Model digest mismatch",
    )
    print(f"Model: {len(model):,} bytes, embedded header and SHA-256 verified")
    if args.inference:
        run_inference(model, inputs, expected)


if __name__ == "__main__":
    main()
