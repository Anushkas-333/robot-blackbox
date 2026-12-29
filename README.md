# Robot Black Box

**An ESP32-S3 incident recorder that decides which robot signals to keep when memory is limited.**

[![Regression checks](https://github.com/Anushkas-333/robot-blackbox/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Anushkas-333/robot-blackbox/actions/workflows/ci.yml)

[Six-page project overview](docs/Robot_Black_Box.pdf) · [Firmware](firmware/main/main.cpp) · [Hardware tests](docs/HARDWARE_TEST_LOG.md) · [Motion results](docs/MOTION_RESULTS.md) · [Benchmark data](docs/benchmarks/)

A fault can happen before a robot has a chance to report it. This prototype keeps a rolling signal history, captures the onset of an event, and runs an INT8 neural network on the microcontroller. It can recover complete recordings after a reset and send the most important ones to a laptop first.

![Two motion clips read from ESP32 flash. The model labeled a brief spike as a tap and a longer burst as vibration.](docs/motion_signals.png)

*Two real MPU6050 captures, plotted on the same scale. The labels are predictions. The vertical line marks the trigger.*

## What the tests showed

| Experiment | Result | What was measured |
|---|---|---|
| [Limited storage](docs/benchmarks/retention.json) | **21/27** collision clips kept by a five-feature model, **9/27** by a CNN | 116 prerecorded KUKA torque clips from two held-out trials. Each of six batches had four recording slots. |
| [Replay under load](docs/benchmarks/load_results.csv) | **0 observed gaps in 240,000 samples** after a UART fix | Four one-minute replays of the same 1 kHz input at different programmed loads. |
| [Motion classification](docs/benchmarks/motion_predictions.csv) | **12/13** held-out clips classified correctly | An independent motion model trained from MPU6050 sessions. All 13 board predictions matched the laptop. |
| [Fresh live test](docs/MOTION_RESULTS.md#live-trial) | **6/6 events saved**, **4/6 labels matched** | Six new timed movements. The model labeled one tap as vibration and one vibration as normal. |
| [Recovery](docs/benchmarks/recovery.json) | Earlier record recovered, incomplete write skipped | A diagnostic build restarted after writing 2,048 of 4,096 payload bytes. |

The four-slot test measures which recordings survive a memory limit. The live recorder journals complete triggered clips to flash and uses the score to rank transfers. The motion experiment uses a separate sensor, dataset and model.

## How it works

| Stage | Implementation |
|---|---|
| Acquire | Replay KUKA torque at **1 kHz** over USB-UART or sample an [MPU6050](firmware/main/sensor.hpp) at **200 Hz** over I²C. |
| Trigger | A [rolling buffer](edge/detector.hpp) keeps 256 samples before an abrupt change, then captures 768 samples starting at the trigger. |
| Score | [TensorFlow Lite Micro](firmware/main/classifier.hpp) runs an INT8 feature model or CNN for torque, or an [eight-feature classifier](edge/motion_features.hpp) for normal motion, taps and vibration. |
| Preserve | The [flash journal](edge/journal.hpp) writes a checksum and commits each complete record last. Unacknowledged records are protected from eviction. |
| Recover | A [Python receiver](edge_transport.py) checks the payload and stores it locally before acknowledging it. FreeRTOS tasks separate acquisition, inference, flash writes and transfer. |

The motion model occupies **3,400 bytes** and used **3,136 bytes** of its 16 KiB tensor arena. Median preprocessing and inference took **4.419 ms** per complete motion clip. Capturing the post-trigger portion takes **3.84 seconds** at 200 Hz. The recorder is for diagnostics and does not control the robot.

## A firmware bug that cost 128 samples

At the highest test load, two 64-sample UART blocks went missing during flash activity. Moving the UART interrupt handler into internal instruction RAM let it run while the flash cache was unavailable. The [full log](docs/HARDWARE_TEST_LOG.md) includes the original failures and the readings after the change.

![Original and revised firmware compared across four load settings](docs/board_load.png)

The percentages are background task settings. Actual CPU utilization was not measured.

## Run the checks

**No hardware or dataset required.** In a clone, use Python 3.12 from the repository root.

```bash
python scripts/check_results.py
```

This checks the published session split, confusion matrix, cue outcomes, timing, UART totals and the model digest. To run the actual INT8 model on the 13 published input vectors, use [uv](https://docs.astral.sh/uv/).

```bash
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python scripts/check_results.py --inference
```

For the C++17 recorder, transport and capture tests, see [portable tests](docs/TESTING.md). GitHub Actions also cross-compiles the firmware. The physical bench tests are documented separately.

## Run it on an ESP32-S3

The tested board has 16 MB flash and 8 MB octal PSRAM. Follow the [wiring and flash guide](docs/BOARD_BRINGUP.md) before running the demo. The trained models are included. For the CH343 USB bridge, a local Python 3.12 environment with Tk and pyserial can launch the guided motion test directly.

```bash
python -m pip install pyserial==3.5
python motion_demo.py
```

Use **Start live test** and follow the six prompts. The 62-second run records the device predictions separately from training and returns to idle. For a headless demo use `python motion_board.py live --port COM8 --seconds 30`, substituting your serial port.

- [Record new motion sessions and retrain](docs/BOARD_BRINGUP.md#guided-collection)
- [Rebuild the torque experiments](docs/TORQUE_PIPELINE.md) and [run the USB replay](docs/USB_DEMO.md)
- [Inspect the production model assets](firmware_assets/) and [test evidence](docs/benchmarks/)

## Data and scope

The torque experiments use published robot recordings from [Zhang et al.](https://doi.org/10.1109/TASE.2020.2997094) and the associated [prepared data](https://zenodo.org/records/6461868), [collision trials](https://zenodo.org/records/21927431) and [intentional contact trials](https://zenodo.org/records/21941203).

The motion dataset contains **89,856 readings from 15 sessions** on a bench-mounted accelerometer. One full session per class was reserved for testing. These results do not establish performance on a live industrial robot or on other mounting surfaces. Wireless transfer has been tested with a local broker and a simulated sender. Physical brownout recovery remains untested.

The repository includes derived test inputs, model weights and benchmark summaries. Raw sensor sessions, device backups and private network settings stay local.

**Anushka Saxena** · Electronics and Communication Engineering, JIIT Noida

Development and testing used AI coding assistance. The [test notes](docs/TESTING.md) distinguish host simulations, device replay and live measurements.
