"""Clip -> C++ features -> actual INT8 inference -> C++ recording."""
from pathlib import Path
import csv
import json
import os
import subprocess
import shutil
from time import perf_counter
import numpy as np
import tensorflow as tf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "trial_validation"
FIX = OUT / "board_fixture"
os.environ["PATH"] = r"C:\msys64\ucrt64\bin" + os.pathsep + os.environ["PATH"]
compiler = shutil.which("g++")
if not compiler:
    raise RuntimeError("GCC missing")
exe = OUT / "live_recorder.exe"
subprocess.run([compiler, "-std=c++17", "-O2", "-Wall", "-Wextra",
                "-static", "live_recorder.cpp", "-o", str(exe)], cwd=ROOT, check=True)
replay = np.loadtxt(FIX / "replay.txt", dtype=int)
np.savetxt(OUT / "live_order.txt", replay[:, :2], fmt="%d")
ref_scores = {int(row[1]):int(row[2]) for row in replay}
expected_inputs = np.fromfile(FIX / "reference_inputs.i8", dtype=np.int8).reshape(-1,5)
info = json.loads((FIX / "info.json").read_text())
interpreter = tf.lite.Interpreter(model_path=str(FIX / "model_int8.tflite"), num_threads=1)
interpreter.allocate_tensors()
inp = interpreter.get_input_details()[0]
out = interpreter.get_output_details()[0]
assert inp["dtype"] == out["dtype"] == np.int8
with np.load(OUT/"raw_fold_0.npz") as fold:
    class_index = int(fold["collision_index"])
saved, requests = [], []
t0 = perf_counter()
proc = subprocess.Popen([str(exe)], cwd=ROOT, text=True, stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, bufsize=1)
try:
    assert proc.stdout is not None and proc.stdin is not None
    total = None
    for line in proc.stdout:
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "INFER":
            record_id = int(parts[1])
            values = np.array([int(v) for v in parts[2:]],dtype=np.int8)
            np.testing.assert_array_equal(values,expected_inputs[record_id])
            interpreter.set_tensor(inp["index"],values.reshape(1,5))
            interpreter.invoke()
            score = int(interpreter.get_tensor(out["index"])[0,class_index])
            assert score == ref_scores[record_id]
            proc.stdin.write(str(score)+"\n")
            proc.stdin.flush()
            requests.append(record_id)
        elif parts[0] == "SAVED":
            saved.append([int(p) for p in parts[1:]])
        elif parts[0] == "DONE":
            total = int(parts[1])
        else:
            raise RuntimeError("Unexpected protocol line: "+line)
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("C++ live process failed")
finally:
    if proc.poll() is None:
        proc.terminate()
        proc.wait()
assert requests == replay[:,1].tolist()
assert total == info["clips"]
ids = [row[1] for row in saved]
expected = set(map(int,(FIX/"expected_ids.txt").read_text().split()))
assert set(ids) == expected and len(ids) == len(expected)
raw = np.fromfile(FIX/"raw_clips.f32", dtype="<f4").reshape(-1,1024)
evidence = np.fromfile(OUT/"live_saved.f32",dtype="<f4").reshape(-1,1024)
np.testing.assert_array_equal(evidence,raw[ids])
with (OUT/"live_saved.csv").open("w",newline="") as stream:
    writer = csv.writer(stream)
    writer.writerow(["batch","id","int8_score"])
    writer.writerows(saved)
summary = {"live_inference_requests":len(requests),"input_mismatches":0,"score_mismatches":0,
           "retained_payloads_verified":len(ids),"elapsed_host_seconds":perf_counter()-t0}
(OUT/"live_validation.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
print(json.dumps(summary,indent=2))
print("Live host inference and C++ recording passed.")

