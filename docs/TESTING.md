# Testing the recorder

## From a clean checkout

Run these commands from the repository root. The first check requires only Python 3.12 and the standard library. The second also runs the bundled models using TensorFlow in a temporary uv environment.

```bash
python scripts/check_results.py
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python scripts/check_results.py --inference
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python model_regression.py
```

The motion check uses eight quantized features per clip. It checks all 13 predictions against board measurements and allows at most one quantization step of runtime variation per output. It does not need a serial port. The torque regression uses the separate [frozen reference](../fixtures/model_reference.json).

### Portable tests

Use Python 3.12, a C++17 compiler and a shell such as Bash. These tests use mock sensors and a simulated flash journal.

```bash
mkdir -p results
g++ -std=c++17 -O2 -Wall -Wextra -Werror edge/test_core.cpp -o results/edge_test
./results/edge_test
g++ -std=c++17 -O2 -Wall -Wextra -Werror edge/test_wire_fixture.cpp -o results/wire_test
./results/wire_test > results/wire_fixture.hex
python -m pip install pyserial==3.5
python -m unittest -v test_transport test_mqtt test_board_replay test_motion_capture
```

On Windows with MinGW-w64 and Python 3.12 on your path, run the equivalent checks in PowerShell.

```powershell
python -m pip install pyserial==3.5
.\scripts\test_host.ps1 -Python python
python -m unittest -v test_motion_capture
```

The journal test simulates interruptions at 731 points. The receiver tests cover corrupt frames, retransmission, missing MQTT chunks and duplicate acknowledgments. Serial tests use mocked packets. No physical device is needed.

### Build without flashing

```bash
python -m pip install platformio==6.2.0
pio run -d firmware -e esp32s3 -j 2
```

The PlatformIO environment targets the ESP32-S3 with 16 MB flash and 8 MB octal PSRAM. The build includes three models. GitHub Actions runs the [portable checks, firmware build and inference tests](../.github/workflows/ci.yml).

## Checks that require equipment or local data

| Check | Required input | Evidence |
|---|---|---|
| Guided motion trial | ESP32-S3, CH343 USB bridge, MPU6050 and Python with Tk and pyserial | [Six prompts and predictions](MOTION_RESULTS.md#live-trial) |
| On-device motion replay | A local training run produces raw test clips and host references for `motion_board.py verify` | [Board predictions](benchmarks/motion_predictions.csv) |
| Complete capture replay | `scripts/validate_motion_stream.py` reads local session CSVs, training metrics, NumPy and g++ | [C++ detector and INT8 comparison](../edge/test_motion_stream.cpp) |
| Torque streaming and recovery | [Original KUKA trial files](TORQUE_PIPELINE.md), board and serial connection | [USB procedure](USB_DEMO.md) |
| Restart and model switching | `motion_release_check.py` uses the original private incident snapshot, torque fixture, motion clips and logs. It checks pending records without acknowledging them. | [Restart and load results](benchmarks/motion_results.json) |

The published measurements are snapshots of specific builds. Retraining replaces the local model assets when `--deploy` is used. The original reference check should then fail if the model has changed. Collect a new independent evaluation before updating the published results.

## Interpreting the evidence

- The 13 reserved clips and six prompted movements are different tests. The first checks classification on complete recordings. The second includes the sensor, trigger, model and flash writer.
- The four-slot experiment ranks preselected torque clips in RAM. The live firmware appends triggered waveforms to flash and ranks them for transfer.
- A controlled software restart or a simulated interrupted write does not establish recovery from electrical power loss.
- Raw captures, local firmware backups, full journal images and credentials are excluded from the repository.
