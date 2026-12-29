# Robot Black Box · USB demonstration

**Question.** When an industrial robot has limited memory, how can it keep useful evidence and recover it after a restart?

The laptop plays back recorded KUKA joint torque at 1,000 samples per second. The ESP32-S3 detects abrupt changes, collects a 1,024-sample window, scores the waveform using an INT8 neural network and stores the incident in flash. Over USB, the laptop requests high-scoring records first, validates the checksum, saves each file and tells the device when it can reclaim the slot.

## Two experiments to explain

**Which recordings should fit in RAM?** The model comparison uses 116 preselected clips and four slots per batch. The five-feature neural network kept 21 of 27 collision clips, while the CNN kept 9. Both ran on the board. The smaller model processed the clips faster in this experiment. A score is a priority, not proof of a collision.

**Can the recorder keep up in real time?** The continuous experiment saves every complete trigger window to the flash journal and prioritizes download. It does not apply the four-slot competition to those windows. With the original firmware, two runs at 75% nominal background load each lost 128 samples. The first missed block in one run started at sample 44,800, just after a window ended at 44,784. Moving the serial interrupt handler to internal RAM let it receive data while flash was busy. Each of four one-minute reruns had zero observed sample loss. Processing still took longer at high load.

## Three-minute walkthrough

1. Open the generated local file `results/board/dashboard.html` after following the [board setup](BOARD_BRINGUP.md). Select an original 75% run. Point out the two lost blocks. Select the IRAM 75% run and compare the acknowledged blocks and time.
2. Sort by AI priority. Explain that sample 256 is where the trigger fired. The first 256 samples show what happened before it. The graph shows a stored torque trace from a replay, not readings from a connected robot.
3. Show [the load chart](board_load.png). Explain why no damaged saved clips is a different claim from no missing stream samples. A gap outside a stored window can leave the recording intact.
4. Explain recovery. Flash records have a checksum and a final marker. In a diagnostic build, the device restarted after writing only 2,048 of 4,096 waveform bytes. After reboot, it served the previous complete record and skipped the incomplete one.
5. Open [the hardware log](HARDWARE_TEST_LOG.md) for the exact measurements, caveats and firmware versions.

## Reproduce the experiment

After [preparing the local torque fixtures](TORQUE_PIPELINE.md), export the stream with `uv run python export_stream.py`. With a USB data cable on the UART socket and no other serial monitor using COM8, run these commands in VS Code PowerShell.

```powershell
Set-Location "$env:USERPROFILE\Documents\robot-blackbox"
$py = 'python'
& $py blackbox_client.py --port COM8 stats
& $py board_replay_check.py --port COM8 --load 75 --manual-reset
& $py board_results.py
& $py viewer.py
```

Wait for the prompt before tapping RST or EN. Keep USB connected. A successful test reports five True values. If a run stops with records pending, use `& $py blackbox_client.py --port COM8 fetch --policy ai` to preserve them before starting again.

## Reproduced measurements

- Benchmarked two INT8 models on ESP32-S3 using 116 held-out robot torque clips. The feature model retained 21 of 27 collision clips in a four-slot-per-batch test.
- Tested a FreeRTOS recorder across four background load settings and verified zero missing samples in 240,000 replayed samples after a UART interrupt change. Validated flash recovery after a controlled partial write.

The USB demo uses recorded robot data. The hardware log identifies the original manual test and subsequent automated runs.
