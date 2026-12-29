# Robot Black Box | MPU6050 results

The ESP32-S3 recorded each of six prompted movements in a 62-second live trial. Two predicted labels differed from the prompts. The device ranks motion clips by tap score. The original KUKA torque experiment is a separate test with a distinct model and dataset.

## Capture and model evaluation

The dataset contains 89,856 samples from 15 separate 30-second recordings, five per activity. The onboard sensor FIFO is stopped and cleared between sessions. Five repeated start tests began at sample 0 with no reported overflows. The accepted sessions have no observed index gaps, sensor errors or overflows.

The trigger checks for abrupt changes in acceleration magnitude. It saved 19 of 20 prompted tap windows and 17 of 20 vibration windows in the recordings used to build the dataset. It also fired five times during normal sessions. These latter examples help distinguish everyday movement from an unusual signal. The trigger is separate from the classifier.

Each event window holds 256 samples before the trigger and 768 from the trigger onward at approximately 200 Hz. The input is a vector of eight features describing movement intensity, abruptness and how motion is distributed in time. Normal sessions also contribute background windows that do not overlap triggered windows.

The training split used 12 sessions and 46 windows. Four-fold cross-validation on the development sessions selected the temporal features with 41/46 correct versus 30/46 for the original features. Normalization and quantization calibration used the training split. Normal session 04, tap session 03 and vibration session 03 were reserved for testing.

| Actual class | Predicted normal | Predicted tap | Predicted vibration |
|---|---:|---:|---:|
| Normal | 4 | 1 | 0 |
| Tap | 0 | 4 | 0 |
| Vibration | 0 | 0 | 4 |

On the 13 reserved clips, both FP32 and INT8 achieved 12/13 correct. A triggered normal movement was classified as a tap. Four of the five normal test windows were background windows. The ESP32 and laptop produced identical quantized input and output vectors for all 13 clips. Median processing was 4.419 ms per clip, with 3,136 bytes used in a 16,384-byte tensor arena. The median excludes collection of 3.84 seconds of data after a trigger, storage and serial transfer.

## Live trial

| Prompt time | Cue | Prediction |
|---:|---|---|
| 6 s | Tap | Tap |
| 15 s | Vibration | Vibration |
| 24 s | Vibration | Vibration |
| 33 s | Tap | Vibration |
| 42 s | Vibration | Normal |
| 51 s | Tap | Tap |

The six prompts produced six detections, six inferences and six commits to flash. There were no extra events or reported sensor, serial, inference or storage errors. The 4/6 result compares predictions with timed prompts. There was no independent instrument measuring the gestures. The trial is too small to estimate field accuracy.

## Other checks

- A USB-controlled restart preserved the first pending event byte for byte. A partition snapshot contained 114 checksum-valid records, including 111 earlier torque records. The three live motion waveforms in the snapshot reproduced the original scores on the board.
- The ESP32 switched between the two torque models and the motion model at two programmed background loads. All 13 motion predictions and score vectors matched the host at both settings. Median processing took 4.427 ms at 0% and 11.932 ms at 75%. The settings specify synthetic load, not measured CPU utilization.
- Replaying all 15 sessions through the C++ detector reproduced 41 event windows and 328 quantized input values from Python. The C++ journal passed 731 simulated interruptions. The MQTT tests used a local broker and a simulated sender. Live wireless performance remains unverified.

## Reproduce the demo

For the no-hardware evaluation, follow the [testing guide](TESTING.md). After [flashing the board](BOARD_BRINGUP.md), run the guided test from the project root with Python, Tk and pyserial installed. The second command is optional and requires a local training run that produced the raw verification clips. The original 13 waveforms are excluded from Git.

```powershell
$py = 'python'
& $py -B .\motion_demo.py
& $py -B .\motion_board.py verify
```

Press **Start live test**. Follow the prompts with a fingertip tap or a gentle two-second wiggle of the support. Leave it still between cues. The program returns to idle after the run. The deployed weights persist across resets. The testing program stores its results outside training.

The public [session table](benchmarks/motion_sessions.csv), [predictions](benchmarks/motion_predictions.csv) and [report](benchmarks/motion_results.json) contain the derived evidence. The local evidence lives under `results/motion`, `results/motion_sessions` and `results/release_checks`. The raw sessions stay under `data/motion`. These directories are ignored by Git. Keep future evaluation recordings separate, test different mounting surfaces and users, and record false triggers during extended normal operation before making reliability claims.
