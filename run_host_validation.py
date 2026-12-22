"""Build the host replay test and validate the actual saved records."""
from pathlib import Path
import csv
import json
import os
import shutil
import subprocess
import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "trial_validation"
FIX = OUT / "board_fixture"
compiler_bin = Path(r"C:\msys64\ucrt64\bin")
os.environ["PATH"] = str(compiler_bin) + os.pathsep + os.environ["PATH"]
compiler = shutil.which("g++")
if compiler is None:
    raise RuntimeError("C++ compiler not found. Install MSYS2 UCRT64 GCC.")
exe = OUT / "host_validation.exe"
subprocess.run([compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-static",
                "host_validation.cpp", "-o", str(exe)], cwd=ROOT, check=True)
subprocess.run([str(exe)], cwd=ROOT, check=True)
info = json.loads((FIX / "info.json").read_text())
rows = list(csv.DictReader((OUT / "clean_saved.csv").open()))
ids = [int(row["id"]) for row in rows]
expected = set(map(int, (FIX / "expected_ids.txt").read_text().split()))
assert len(ids) == len(set(ids)) == info["expected_retained"]
assert set(ids) == expected
raw = np.fromfile(FIX / "raw_clips.f32", dtype="<f4").reshape(-1,1024)
saved = np.fromfile(OUT / "clean_saved.f32", dtype="<f4").reshape(-1,1024)
np.testing.assert_array_equal(saved, raw[ids])
rows = list(csv.DictReader((OUT / "queue_stress.csv").open()))
assert int(rows[0]["dropped"]) == 0
assert int(rows[0]["retained_collisions"]) == info["expected_collision_retained"]
assert all(int(row["input_mismatches"]) == 0 for row in rows)
assert int(rows[-1]["dropped"]) > 0
print(f"Verified {len(ids)} exact saved payloads, matching Python INT8 selection.")
print("Host C++ test passed.")

