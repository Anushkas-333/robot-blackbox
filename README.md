# Robot Black Box

**An ESP32-S3 incident recorder for investigating robot collisions.** It scores torque recordings on the device, preserves evidence across resets and sends higher-priority clips to a laptop first.

[Hardware results](docs/HARDWARE_TEST_LOG.md) · [Run the USB demo](docs/USB_DEMO.md) · [Firmware](firmware/main/main.cpp) · [Benchmark CSV](docs/benchmarks/load_results.csv)

## What happens when storage competes with incoming data?

The first firmware missed **128 samples** in each of two tests at the highest background load. The gaps occurred immediately after the recorder completed an incident window. Moving the UART interrupt handler into internal instruction RAM let the ESP32 keep receiving serial data while flash was busy. The revised firmware received **240,000 samples across four one-minute replays with no observed gaps**.

![Missing samples by firmware version and processing latency on the ESP32-S3](docs/board_load.png)

Each run used the same recorded KUKA joint-torque segment at 1 kHz. The 11 windows in each run represent repeated captures of the same events. The percentages describe a programmed background task. Actual processor utilization was not measured.

## How it works

```text
Recorded torque over USB → adaptive trigger → 1,024-sample window
                                                   ↓
Laptop viewer ← verified transfer ← flash journal ← INT8 score
```

1. **Detect** abrupt changes using a threshold that adapts to recent signal noise. Keep 256 samples before the trigger and 768 starting at the trigger.
2. **Score** each window using five time-domain features and a quantized neural network. Compare it with a small convolutional network on the same input clips.
3. **Record** complete windows with a checksum and write the commit marker last. Separate FreeRTOS tasks handle reception, detection, inference, storage and transfer.
4. **Recover** complete records on restart. Reclaim a record only after the laptop verifies and acknowledges its contents.

## What the hardware tests showed

| Test | Observation |
|---|---|
| Four-slot recording policy | In six batches of 116 total held-out clips, the feature model retained 21 of 27 collision clips. The CNN retained 9. |
| Median processing time per clip | 2.943 ms for the feature model and 4.017 ms for the CNN on the initial build. |
| Continuous USB replay | The final 75% load run received 938 of 938 blocks and recovered all 11 windows after reset. |
| Interrupted append | A controlled restart after 2,048 of 4,096 payload bytes preserved the previous record. The recorder skipped the incomplete record. |

The four-slot experiment tests which clips to keep in limited RAM. Continuous replay stores complete triggers in flash and ranks them for transfer. Retention and detection accuracy measure different outcomes.

**Limits.** These tests use prerecorded industrial robot data. A controlled restart does not establish behavior during an electrical brownout. Wireless and live-sensor validation are deferred. The recorder is a diagnostic prototype. It does not control a robot.

## Try it without hardware

Run the portable tests from a clone using Python 3.12 and a C++17 compiler. No robot dataset is needed for these checks.

```bash
mkdir -p results
g++ -std=c++17 -O2 -Wall -Wextra -Werror edge/test_core.cpp -o results/edge_test
./results/edge_test
g++ -std=c++17 -O2 -Wall -Wextra -Werror edge/test_wire_fixture.cpp -o results/wire_test
./results/wire_test > results/wire_fixture.hex
python -m unittest -v test_transport test_mqtt test_board_replay
```

The frozen model check uses derived features included in this repository.

```bash
uv run --no-project --python 3.12 --with "tensorflow==2.20.0" python model_regression.py
```

For hardware setup, see the [board guide](docs/BOARD_BRINGUP.md). The [hardware log](docs/HARDWARE_TEST_LOG.md) includes the laptop versus device score differences. See [software validation](SOFTWARE_RESULTS.md) and [held-out trials](SOFTWARE_RESULTS_EXTENDED.md) for the earlier research experiments. Paths under `results/` refer to generated local files. The repository includes [measured summaries](docs/benchmarks/) and excludes raw waveforms, local device backups and generated dashboards.

## Run the software phase again

Use Python 3.12, uv and a C++17 compiler. On Windows the host build expects GCC from MSYS2 UCRT64 on PATH or at the standard installation location. The TensorFlow 2.20 environment is isolated from the scikit-learn project.

Download the three joint-1 CSVs from the [prepared KUKA dataset](https://zenodo.org/records/6461868) into data/. Place the first collision and contact tar.zst archives in data/raw_data/. Original archives and generated binary data are ignored by Git.

Use PowerShell in the project folder.

```powershell
uv sync
uv run python train_model.py
uv run --no-project --python 3.12 --with "tensorflow==2.20.0" python quantize_model.py
uv run --no-project --python 3.12 --with "tensorflow==2.20.0" python benchmark_models.py
uv run python export_clips.py
uv run python prepare_raw_data.py
uv run python validate_raw_trials.py
uv run --no-project --python 3.12 --with "tensorflow==2.20.0" python validate_quantized_trials.py
uv run python run_host_validation.py
uv run --no-project --python 3.12 --with "tensorflow==2.20.0" python run_live_validation.py
uv run python summarize_results.py
```

Optional preliminary checks include feature_reference.py followed by feature_check.cpp, memory_sweep.py, compare_memory.py and fault_test.py. Build the C++ checks with the UCRT64 bin directory on PATH.

## Data sources

- [Prepared joint torque data](https://zenodo.org/records/6461868)
- [Raw collision trials](https://zenodo.org/records/21927431)
- [Raw intentional contact trials](https://zenodo.org/records/21941203)
- [Zhang et al. original collision detection study](https://doi.org/10.1109/TASE.2020.2997094)

Data is credited to the original researchers. This project studies how record selection, model precision, memory capacity and input interruptions affect retained evidence. It is a diagnostic software prototype.

Development and testing involved substantial AI coding assistance. The hardware log distinguishes on-device measurements, replay experiments and simulations.
