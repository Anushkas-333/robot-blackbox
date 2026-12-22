# Intelligent Robot Incident Recorder

Independent embedded AI project — memory-constrained incident retention and quantization reliability using real KUKA joint torque recordings.

## Current N8R8 software

The firmware application, both INT8 model deployments, adaptive causal detector, FreeRTOS pipeline, persistent journal, serial and MQTT upload protocols, dashboard and host regression checks are implemented. The ESP32-S3 N8R8 cross-build succeeds. Actual target execution and physical tests await the board.

- [Board bring-up and exact commands](docs/BOARD_BRINGUP.md)
- [On-device test log](docs/HARDWARE_TEST_LOG.md)
- [Software results](SOFTWARE_RESULTS.md)
- [Extended software validation](SOFTWARE_RESULTS_EXTENDED.md)

Open results/board/demo_dashboard.html to view the real host fixture. Run scripts/test_all.ps1 from PowerShell for local tests. The VS Code Tasks menu has build, flash, host regression and demo viewer tasks.
## What is working

- Python signal processing and model training on prepared data.
- FP32 and INT8 TFLite conversion with paired inference validation.
- Trial-separated five-fold experiments using 594 clips from ten original robot trials.
- Fixed-capacity C++ recorder that retains complete 1,024-sample payloads.
- Memory capacity sweeps, constructed missing-sample tests and simulated bounded-queue overload.
- C++ signal feature and quantized input parity, plus live host INT8 requests and byte-for-byte verification of saved payloads.

Read [software results](SOFTWARE_RESULTS.md) for the measured outcome, plots, scope and limitations. The model runs in the host TFLite interpreter. The offline queue fixture replays the scores, and the live integration sends fresh inference requests from C++ to TensorFlow Lite for each recording. Actual ESP32 inference and FreeRTOS execution are next.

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

## Architecture

```text
Recorded joint torque -> five features -> calibrated INT8 inference
                                              |
                              bounded FIFO -> score-based recorder
                                              |
                                     retained raw clips
```

- The actual ESP32 implementation will acquire correctly framed sensor replay packets, extract these features, and invoke the generated INT8 model on the microcontroller.
- recorder_core.hpp defines the portable fixed-size recorder and FIFO used in the host validation. Synchronization is necessary when concurrent FreeRTOS tasks access queues.
- firmware_assets/ contains the preselected fold 1 model and its exact feature normalization and tensor scales. The fixture and expected outputs are generated under results/trial_validation/board_fixture/.
- The host validation saves a manifest and full payloads for verification. Each replay batch simulates a period without offloading.

## Data sources

- [Prepared joint torque data](https://zenodo.org/records/6461868)
- [Raw collision trials](https://zenodo.org/records/21927431)
- [Raw intentional contact trials](https://zenodo.org/records/21941203)
- [Zhang et al. original collision detection study](https://doi.org/10.1109/TASE.2020.2997094)

Data is credited to the original researchers. This project studies how record selection, model precision, memory capacity and input interruptions affect retained evidence. It is a diagnostic software prototype.


