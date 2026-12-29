"""Generate a local full-session reference from the original captures and check C++."""

import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))


def main():
    from motion_dataset import clip_offsets, features, read_csv

    info = json.loads((root / "results/motion/metrics.json").read_text())
    if info["model"] != "temporal":
        raise RuntimeError("This test uses the temporal motion encoder")
    folder = root / "results/release_checks"
    folder.mkdir(parents=True, exist_ok=True)
    fixture = folder / "stream_reference.dat"
    scale, zero = info["input_quantization"]
    with fixture.open("wb") as output:
        for group in info["sessions"]:
            signal, _ = read_csv(root / group["file"])
            positions = [i for i, k in clip_offsets(signal, group["label"]) if k == "trigger"]
            if [i + 256 for i in positions] != group["triggers"]:
                raise RuntimeError("Trigger positions changed")
            output.write(struct.pack("<II", len(signal), len(positions)))
            output.write(signal.astype("<f4").tobytes())
            for start in positions:
                x = np.asarray(features(signal[start : start + 1024], True), np.float32)
                z = ((x - info["mean"]).astype(np.float32) / info["scale"]).astype(np.float32)
                q = np.clip(np.rint(z / np.float32(scale) + zero), -128, 127).astype(np.int8)
                output.write(struct.pack("<I", start + 256) + q.tobytes())
    exe = folder / "stream_test.exe"
    subprocess.run(
        [
            "g++",
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            str(root / "edge/test_motion_stream.cpp"),
            "-o",
            str(exe),
        ],
        check=True,
    )
    subprocess.run([str(exe), str(fixture)], check=True)


if __name__ == "__main__":
    main()
