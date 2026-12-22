# On-device test record

Complete after the real board arrives. Use the current build SHA-256 in results/firmware-n8r8. This file records measured board tests, not laptop estimates.

| Test | Device / experiment | Measured evidence | Status |
|---|---|---|---|
| Flash and boot | ESP32-S3 N8R8 | COM port and boot log | Pending |
| Model equivalence | 116 feature-model fixture | input/score mismatches, XYZ not used | Pending |
| CNN equivalence | 116 CNN fixture | 29,696 inputs and saved IDs | Pending |
| Memory | Idle / inference / capture / Wi-Fi | arena used/reserved, heap, min heap, PSRAM | Pending |
| Continuous timing | 1 kHz replay, load 0/25/50/75 | samples, lateness, inference timing, queue drops | Pending |
| Flash | reset after commit | CRC and matching saved record IDs | Pending |
| Flash | interrupted write | reset count, power cycles, incomplete records rejected | Pending |
| Network | interrupted hotspot link | unique records, duplicates, resume and byte rate | Pending |
| Optional sensing | MPU6050 or ADXL345 | I2C ID, sampling, FIFO overflows, own labeled sessions | Pending |
| Final demo | laptop viewer | verified reconstruction and sorted uploads | Pending |

Keep results/board CSV and JSON output separate from host-simulated tests. Confirmed records can be reclaimed after application acknowledgement. Retained collision evidence is a diagnostic aid and does not control a robot or certify safety.
