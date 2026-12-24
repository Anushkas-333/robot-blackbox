# ESP32-S3 hardware test log

## USB bring-up, 23 December 2026

Windows detected a CH343 adapter on COM8. The ROM identified an ESP32-S3 revision 0.2 with 16 MB quad flash and 8 MB embedded PSRAM. The full original flash backup passed an esptool digest comparison before upload. The bootloader, partition table and application all passed write verification. The project uses N16R8 settings, including 80 MHz octal PSRAM. The application partition remains 4 MiB and the incident journal remains 1 MiB.

- Application image size was 1,086,192 bytes. SHA-256 was `0A5E18D5B4E268787E820F2FA2259F6D3D460CB6CB307F67EE5747894F597C17`.
- Boot status reported 8,388,608 bytes of PSRAM and 116,132 bytes of free internal heap. After the CNN fixture, 91,556 bytes of internal heap were free. These snapshots do not measure peak system memory during capture or wireless transfer.
- Evidence is local in `results/firmware-n16r8/build_receipt.json` and `results/board/`. The upload log, startup counters, both model JSON files, timing CSV files and score recheck are preserved in `results/board/first_usb_20261223/`.

## Model results on the board

The laptop sent the same 116 prerecorded KUKA clips from two held-out trials to each model. Each batch retained at most four complete waveforms. There were 27 collision clips across six batches. This measures recording decisions on preselected clips. It does not establish continuous collision recall or physical sensor performance.

| Measurement | Five-feature INT8 | CNN INT8 |
|---|---:|---:|
| Input values matching laptop | 580/580 | 29,696/29,696 |
| Collision scores differing from laptop | 3/116 | 26/116 |
| Largest absolute difference in INT8 steps | 15 | 6 |
| Saved waveforms validated byte for byte | 24/24 | 24/24 |
| Same saved ID set as laptop | Yes | No |
| Collision clips kept by board | 21/27 | 9/27 |
| Collision clips kept by laptop | 21/27 | 8/27 |
| Median processing time | 2.943 ms | 4.017 ms |
| 95th percentile, nearest rank | 2.973 ms | 4.042 ms |
| Maximum processing time | 3.256 ms | 4.252 ms |
| Tensor arena used / allocated, bytes | 3,144 / 16,384 | 8,632 / 40,960 |

The ESP32 timed preprocessing and model evaluation on each 1,024-sample clip. This excludes serial transfer, waiting for samples, flash storage and upload. The board reported zero bad frames, input drops, inference queue drops and inference errors across 232 initial evaluations and 29 targeted repeats. The fixture uses RAM. No persistent incident was written.

All 29 differing collision scores repeated exactly on the device. The five-feature differences occurred at IDs 18, 46 and 69. The largest was -38 on the laptop versus -53 on the board. Reconstructing the four-slot selection using the CNN scores indicates that the ESP32 picked IDs 2 and 96 in place of 56 and 114. The original fixture recorded the set comparison as false. The individual substitutions were reconstructed from the CSV scores and arrival order.

A follow-up laptop run with TensorFlow Lite BUILTIN_REF reduced the CNN collision-score differences to 3 of 116, each by one step. The feature model still had three differences. Runtime choice affects the comparison. The exact cause remains open. Preserve the original reference. Use the feature model as the default based on retention and measured latency for this fixture.

## First manual reset trial

The user pressed RESET after the flash writes finished. All five audit checks passed. The ESP32 recovered all 11 candidate recordings, with no missing samples, queue drops, storage errors or inference errors. The median of the 11 processing times was 3.084 ms and the maximum was 3.165 ms. Record 3 (score 127) arrived before record 1 (score -62), demonstrating priority delivery. The scores are signed INT8 values. These results cover one replay and a restart after completed writes. The number of triggers alone does not establish how many were true collisions.

Evidence is in `results/board/replay_20261223_214356/`. The board dashboard is generated from the local inbox. Regenerating it after additional runs will include those records too.

## Serial capture under load

The UART interrupt handler now runs from internal instruction RAM (IRAM), so it can keep collecting bytes while flash operations disable cached code. The original firmware missed one 64-sample block at the 50% setting and two at 75%. A second original 75% test reproduced the loss. Both missed blocks in that repeat started immediately after complete event windows, at samples 44,800 and 54,592. This pattern supports the flash contention explanation. We did not measure individual hardware interrupts.

| Nominal background load | Original missing | Updated missing | Updated blocks acknowledged | Updated median / max (ms) | Verified recordings |
|---|---:|---:|---:|---:|---:|
| 0% | 0 | 0 | 938/938 | 3.027 / 3.266 | 11/11 |
| 25% | 0 | 0 | 938/938 | 3.029 / 5.770 | 11/11 |
| 50% | 64 | 0 | 938/938 | 3.031 / 8.181 | 11/11 |
| 75% | 128 twice | 0 | 938/938 | 10.537 / 10.765 | 11/11 |

![Load and incident processing results](board_load.png)

The updated firmware passed all five checks on every run. Across four repeats of the same 60-second segment, the board acknowledged 3,752 blocks and received 240,000 samples. Each run captured the same 11 candidate events. These are 44 saved copies of 11 windows. The workload settings drive a background task and do not measure actual CPU utilization. Each timing covers preprocessing and inference for one complete window, excluding acquisition, queuing, storage and network delay. At 75% nominal load, processing took about 3.5 times as long as at idle. No broader reliability guarantee follows from these short trials.

The new build had 98,996 free internal heap bytes at boot compared with 116,132 before the change. The updated application SHA-256 is `6C29BBB9C63E16C45CE1B7AD7D596C19031B86B1A8A67480BFDAD55CC43010CA`. The earlier model comparison above used the original firmware. The torque model weights and normalization were unchanged. The original application is archived under `results/board/first_usb_20261223/original_firmware/`.

Use `board_results.py` to recheck saved records against the original waveforms and export `results/board/load_results.csv`. Open `results/board/dashboard.html` and switch between the original 75% run and its IRAM rerun. The original run has intact saved clips despite loss elsewhere in the incoming stream. This is why the viewer separates both counters.

## Interrupted record on physical flash

A temporary diagnostic application restarted the ESP32 after writing the first 2,048 bytes of its second 4,096-byte payload. The boot log confirmed a software reset. Direct inspection of the flash slot confirmed the first half matched the source waveform, the remaining half was erased and the commit word was still unwritten. The normal application was restored and verified. It recovered the previous complete record (78), ignored the unfinished record and reused sequence 79 successfully in the next 0% replay. That replay also verified all 11 recordings after an external reset over USB.

This exercises an interrupted multi-step append on device. A real voltage drop in the middle of a flash programming operation remains untested. Local evidence is in `results/board/interruption/`. The special build restarts on its second payload. Use the normal image in `results/firmware-n16r8/` for routine operation.

## Model regression after the interrupt change

The board repeated both 116-clip tests. Every collision score matched the previous board build for the same clip. The five-feature model retained 21 collisions and took a median of 2.815 ms. The CNN retained 9 with a median of 4.030 ms. The earlier laptop differences remain. See `results/board/updated_fixture/` for the separate timing logs and archived IRAM image.

## Final USB acceptance test

The installed application adds optional connection status reporting and retains the IRAM change. Its SHA-256 is `6A81D1220C36C6A1DBEBD2ECC880452A8F9BC7CC3D2E6BE4AE5ADE7014C81C93`. The last 75% nominal-load test ran with Wi-Fi disconnected. It received 938/938 blocks with no missing samples and verified all 11 waveforms after a reset. The median event processing time was 10.584 ms and the maximum was 10.776 ms. This confirms the high-load USB path on the final application. The complete four-load comparison above belongs to the preceding IRAM build. The local run directory is `results/board/replay_20261223_222523/`.

The dashboard contains repeated tests. Select Final USB for the last 11 captures. Across all sessions there are 111 records, including 110 windows from repeated replays and one recovered record from the interrupted append test. Each stored file passed checksum verification.

## Wireless and portfolio notes

The loopback test restarted a real MQTT broker after 512 bytes using a simulated sender with a verified ESP32 record. The receiver retried the full record and stored a single file despite a duplicate transfer. The local test issued exactly one application-level acknowledgment. This exercise used no radio.

A concise project description for an interview is “I tested an ESP32-S3 recorder that prioritizes robot torque events with an INT8 neural network. Stress testing exposed dropped serial samples during recording. Moving the serial interrupt handler into internal RAM eliminated observed gaps in four one-minute replays. I verified recovery by comparing stored waveforms with the source after restart.”

Development and testing were AI-assisted. Distinguish personally performed experiments from automated firmware changes, and identify the input as replayed industrial robot data. This incident recorder is intended for diagnosis only.

## Hands-on experiments

Start in the VS Code PowerShell terminal. Keep the board on its UART USB socket. Close other serial monitors. If the port changes, replace COM8 with the new port.

```powershell
Set-Location "$env:USERPROFILE\Documents\robot-blackbox"
$py = 'D:\robot-blackbox-tools\venv\Scripts\python.exe'
& $py blackbox_client.py --port COM8 stats
& $py board_replay_check.py --port COM8 --manual-reset
```

1. Let the 60-second stream finish. The laptop expects 11 complete trigger windows from 60,000 samples. These windows are candidates for review.
2. When prompted, tap RESET (EN or RST) once. Keep USB connected. Press Enter in the terminal. Leave time for the rate-limited download.
3. Check that the five final checks are all True. They cover transfer, counters, trigger reports, waveform bytes and priority order. Inspect `results/board/replay_*/audit.json` and the reset log. A successful run verifies recovery of completed writes. It does not verify survival of a power interruption mid-write.
4. Run `& $py viewer.py` and open `results/board/dashboard.html`. Choose a waveform and explain why it was saved.
5. Repeat with `--load 25`, `--load 50` and `--load 75` instead of `--manual-reset`. Compare timing and drop counters. These are nominal load settings. Use the [bring-up guide](BOARD_BRINGUP.md) for the isolated hotspot experiment.

| Experiment | Evidence | Status |
|---|---|---|
| Continuous torque replay and reset | 60,000 samples at 1 kHz, 938/938 blocks acknowledged, 11/11 complete windows recovered after manual reset, waveform bytes and priority order verified | Passed at nominal load 0 |
| Load sweep | Updated firmware collected 240,000 samples across four runs | Passed |
| Interrupted append | Partial payload and absent commit marker verified | Software restart passed. Physical power cut untested |
| Local Wi-Fi / MQTT interruption | Local simulation passed. Two board connection attempts timed out. No wireless result claimed | Deferred by choice |
| Optional sensor | Sample rate, FIFO overflows and separate labeled motion sessions | USB-only setup, deferred |
| Board dashboard | Verified files and run summaries | Generated, browser review pending |
