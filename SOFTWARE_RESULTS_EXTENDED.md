# Robot Black Box extended software validation

## Build and scope

The final software targets the ESP32-S3 N8R8 board with 8 MB flash and 8 MB octal PSRAM. Cross-compiled using ESP-IDF 5.5, PlatformIO 6.12.0 and esp-tflite-micro 1.4.4.

- App image: **10,85,440 bytes**.
- PlatformIO linked application flash use: **10,85,041 bytes** of the 4 MiB app partition.
- PlatformIO RAM figure: **1,31,876 bytes** of 327,680 bytes (static/linker estimate, not whole runtime peak).
- Firmware SHA-256: A58C787BF54CC813AC129B1C5B44A66836356AD753884A3411D4750DF7736DB6.
- Image checksum and validation hash passed esptool inspection.
- The partition table includes a 1 MiB durable incident journal (128 × 8 KiB slots). At capacity the journal refuses further unacknowledged-record replacement and exposes the failure in counters.

The binary and verified build configuration are in `results/firmware-n8r8/`. Runtime board inference, RAM, timing, continuous acquisition, flash power interruption and actual Wi-Fi link tests require the physical device.

## System

```text
Raw torque replay / optional physical acceleration (I2C FIFO)
  -> input task -> causal trigger + 1024-sample window
  -> feature INT8 (baseline) or CNN INT8 (comparison)
  -> bounded queue -> CRC and committed flash records
  -> selected priority -> USB or MQTT chunks -> durable laptop inbox
  -> interactive waveform viewer
```

The code uses separate FreeRTOS input, trigger, inference, storage, upload, sensor and controlled-load tasks. Capture distinguishes torque and acceleration sources plus the model used. Unsupported/unknown sensor gaps reset the in-progress window and raise counters. MPU6050 and ADXL345 support is optional, with source-specific motion model training prepared but no real motion model yet. The sensor FIFO overflow's precise lost sample count is unknown.

## Tested software

| Test | Result |
|---|---|
| Existing host C++ feature parity | 8,593 clips, zero mismatches within tolerance |
| Existing host live inference and payload recording | 116 requests, zero input/score mismatch, 24 complete payloads verified |
| Causal adaptive detector | 10 source trials, grouped training/test |
| Journal | 731 simulated interrupted-write cases passed; ACK retry, full capacity protection, rotation and corruption passed |
| Serial framing | CRC known vector, malformed-frame handling, C++/Python byte parity passed |
| MQTT receiver | Reordered, duplicate, missing and corrupt chunk tests passed; real loopback broker verified durable save and application ACK |
| CNN preprocessing | 116 windows, 29,696 quantized inputs, zero integer mismatches |
| Model regression | 116 derived-feature input rows, 580 quantized inputs, zero changed retention IDs versus reference; float model retained 22 collision records, INT8 retained 21 |
| Board client simulation | Both 116-clip transfer fixtures passed, returned 24 payloads each with IDs and bytes matching the matching host reference; uses an emulated device |
| Dashboard | All 24 real host-fixture records loaded, sorting, waveform rendering and CSV export passed automated browser check |
| Motion training workflow | 15 explicitly synthetic sessions exercised capture CSV processing, grouped split and INT8 export. Synthetic output is excluded from deployable assets. |
| Local CI | Test scripts passed locally; GitHub Actions workflow prepared. Remote CI runs need repository publication. |

## Continuous trigger pilot

The ten original trials have 297 annotated events including 139 collisions. Each test fold uses trigger parameters selected using the other eight trials. All results are laptop evaluation on real recorded signals.

| Trigger | Collisions detected | Annotated events detected | Unmatched triggers/hour |
|---|---:|---:|---:|
| Fixed 8-sample change | 108/139 (77.70%) | 112/297 | 53.75 |
| Tuned span and threshold | 104/139 (74.82%) | 165/297 | 255.76 |
| Adaptive noise and training false-trigger constraint | 132/139 (94.96%) | 133/297 | 16.68 |

The adaptive method uses a causal 8-sample difference, 0.35 Nm floor, exponentially weighted background-change reference and an 8× multiplier. It preferentially finds sharp collisions; it matches only 1 of the 158 intentional-contact annotations in this pilot. This matters for documenting application scope. The five-feature classifier still models collision/contact/normal windows. We cannot use retrospective annotation timestamps as input to a live trigger.

The mixed backlog benchmark interleaves held-out trials by relative time and compares identical candidates, a constructed workload. With four records per 20 arrivals, the adaptive method's candidates led to 38 collision records retained by newest-first, 39 by peak and 39 by feature INT8 across all 139 annotated collisions. The oracle ceiling was 40. This tie shows that AI alone cannot compensate for event detection or limited memory. See [adaptive curves](docs/adaptive_benchmarks.png) and results/stream_adaptive/benchmark.json.

## Neural model comparison

The 1D CNN uses a 4-sample boxcar followed by decimation from 1024 to 256 samples, two convolutional layers and global average pooling. It is trained on the same five trial-grouped splits as the feature classifier, and calibrated on training folds only. The waveform CNN's INT8 model is 4,320 bytes. Standardization differs by training fold.

| Method | Collision clips retained with four slots per batch |
|---|---:|
| Latest | 33/139 |
| Peak | 92/139 |
| Five-feature INT8 | 106/139 |
| Waveform CNN FP32 | 50/139 |
| Waveform CNN INT8 | 52/139 |

The feature model is the deployment default. The CNN is supported for controlled comparison; its learned waveform representation did not improve this small-data experiment.

At equal capacity reserved for **records plus model arena**, with 4,108 bytes per record and proposed firmware arena allocations of 16 KiB (features) and 40 KiB (CNN), the calculated replay comparison is:

| Budget | Latest | Peak | Feature INT8 | CNN INT8 |
|---|---:|---:|---:|---:|
| 32 KiB | 58/139 | 116/139 | 88/139 | 0/139 |
| 48 KiB | 88/139 | 127/139 | 129/139 | 14/139 |
| 64 KiB | 113/139 | 138/139 | 133/139 | 59/139 |

This is a calculated budget sweep with common acquisition buffers and task overhead excluded. Actual target measurements will refine arena reservations and the total-memory trade-off. It demonstrates that there is no universal AI advantage when memory is tight.

## Independent unseen trial evaluation

A first additional evaluation froze the first development-fold models and adaptive trigger before reading the new source trials. It used collision batches 02–04, all downloaded and verified by Zenodo MD5, containing **15 new collision trials**. The model did not train on these trials. Results are in results/unseen_collision/.

- 438/476 annotated collisions detected (92.02%).
- Trial-bootstrap 95% interval for collision recall: 88.91%–95.15%.
- 14 unmatched triggers over 3,216.669 seconds (15.67 per hour).
- On annotation-centered clips and sampled normal windows within those trials, the feature INT8 model achieved 788/952 classification accuracy (82.77%), and the CNN INT8 model 461/952 (48.42%).
- That independent subset has collision and normal examples only. It does not establish contact-class performance.

All six additional archives have now been downloaded and verified. The full independent evaluation includes 30 source trials (15 collision and 15 contact), and 968 annotated events. The trigger identified 438/476 collisions and 12/492 deliberate contacts, with 32 unmatched triggers across 5,614.319 s (20.52/h). This is a collision-focused detector. The preselected-window comparison uses all three classes (1,936 windows). Reference normal windows were sampled away from annotated events and are not independently verified zero-contact labels. The feature INT8 model classified 1,605/1,936 correctly (82.90%), versus 1,164/1,936 (60.12%) for the CNN; both remained frozen throughout this evaluation. The feature FP32 version classified 1,610 correctly and 29 class choices changed after INT8 conversion. The CNN FP32 version classified 1,162 correctly and five choices changed.

| Constructed mixed workload | Latest | FIFO | Peak | Feature INT8 | CNN INT8 | Oracle |
|---|---:|---:|---:|---:|---:|---:|
| Four slots per 20 arrivals | 95 | 108 | 107 | 112 | 112 | 117 |
| First 20 KiB per held-out trial pair | 53 | 74 | 66 | 75 | 74 | 75 |

Counts are annotated collision records across the 15 constructed mixed pairs, out of 476 annotated collisions in total; collisions missed by the trigger remain in the denominator. The upload comparison uses raw 4 KiB clip payload sizes and excludes network framing. AI improves upon peak here, but offers only one more delivered collision than FIFO. The pilot and new trials share robot-data sources, so generalization to other robots is unverified.

See [unseen trial chart](docs/unseen_results.png), results/unseen/trial_metrics.csv, results/unseen/summary.json and results/unseen/frozen_manifest.json. Reproduce with scripts/download_unseen.ps1, prepare_unseen.py and evaluate_unseen.py.

## Sources and evidence

- [Prepared KUKA joint-torque data](https://zenodo.org/records/6461868)
- [Raw collision records](https://zenodo.org/records/21927431)
- [Raw contact records](https://zenodo.org/records/21941203)
- [Reference paper](https://doi.org/10.1109/TASE.2020.2997094)
- [Board bring-up procedures](docs/BOARD_BRINGUP.md)
- [Unfilled on-device measurements](docs/HARDWARE_TEST_LOG.md)

The actual robot dataset is a diagnostic research dataset. No collision-avoidance or safety certification is claimed. The code was produced with substantial AI programming assistance, and the individual hardware and experiment log should describe the student's own decisions, measurements and analysis.


