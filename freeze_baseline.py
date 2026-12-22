"""Hash the frozen models and fixture files so regression checks can detect changes."""
from pathlib import Path
import hashlib,json,argparse
include=[Path("firmware_assets")/name for name in ("model_int8.tflite","model_data.h","model_config.h","cnn_model.h","cnn_config.h","trigger.h")]
fixture=Path("results/trial_validation/board_fixture")
include += [fixture/name for name in ("raw_clips.f32","reference_inputs.i8","replay.txt","expected_ids.txt","info.json")]
include += [Path("results/cnn")/name for name in ("fold_0_int8.tflite","reference_cnn_inputs.i8","reference_cnn_clips.f32")]
hashes={path.as_posix():dict(bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest()) for path in include}
parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--refresh",action="store_true");args=parser.parse_args()
manifest=Path("results/frozen_baseline.json")
if manifest.exists() and not args.refresh:
    if json.loads(manifest.read_text())!=hashes:raise SystemExit("Frozen fixture or model differs; examine the change before refreshing.")
else:manifest.write_text(json.dumps(hashes,indent=2))
print(f"Recorded SHA-256 hashes for {len(hashes)} files.")

