# Software validation results

## Trial-separated evaluation

The trial-separated benchmark uses 594 clips (297 annotated contact events and 297 reference no-contact windows) from ten source trials (five collision and five intentional-contact trials). No-contact examples were selected away from annotated events. Five folds each held out one trial of each event type, and the scaler and model were fitted only on the other eight trials. This is a pilot on the same robot and acquisition setup.

- FP32 accuracy — **87.04%** (517/594)
- Actual INT8 accuracy — **86.87%** (516/594)
- Changed class predictions — **7** of 594
- Model file sizes — FP32 3092–3144 bytes. INT8 3352–3384 bytes.
- This tiny INT8 model file is larger because the conversion adds quantization metadata. Board RAM and speed still require measurement.

## Collision evidence retained

Every policy saw the same shuffled held-out clips within each fold. At four slots, the result was as follows.

| Method | Collision clips kept | Retention |
|---|---:|---:|
| Most recent | 33/139 | 23.74% |
| Largest torque change | 92/139 | 66.19% |
| FP32 | 107/139 | 76.98% |
| INT8 | 106/139 | 76.26% |
| Oracle ceiling | 113/139 | 81.29% |

Quantization lost 4 previously saved collisions and recovered 3 others. Overall retention changed by -0.72 percentage points. The model can change the identity of retained records even when aggregate accuracy barely changes.

![Paired retention curves](docs/trial_retention.png)

## Missing-data stress test

A seeded 20% sample of each held-out fold (117 clips in total) was degraded with a contiguous sample gap. Missing values were replaced with the last available sample. Each gap length used the same selected clips and starting positions.

| Gap (samples) | INT8 collisions saved | Retention |
|---:|---:|---:|
| 0 | 106/139 | 76.26% |
| 8 | 106/139 | 76.26% |
| 32 | 103/139 | 74.10% |
| 128 | 100/139 | 71.94% |
| 256 | 93/139 | 66.91% |

![Gap test](docs/trial_faults.png)

## C++ host validation

The C++ feature implementation agreed with the original Python feature calculation on all 8,593 preliminary clips within the stated tolerance. For the predetermined first trial fold, the integrated replay also matched all 580 quantized input values (116 clips × 5 features) and preserved the same 24 clip IDs as Python. Every retained 1,024-sample payload was checked byte for byte.

The bounded queue holds four clips and drops new arrivals when full. The consumer pause is a simulated delay, measured in abstract replay ticks. The scores were computed using real INT8 inference in TensorFlow Lite on the laptop before replay.

| Pause (ticks) | Dropped input clips | Collision clips retained | Peak queue depth |
|---:|---:|---:|---:|
| 0 | 0/116 | 21/27 | 1 |
| 4 | 6/116 | 21/27 | 4 |
| 8 | 30/116 | 18/27 | 4 |
| 12 | 54/116 | 16/27 | 4 |

![Queue stress](docs/queue_overload.png)

Host C++ recorder object size is 16,440 bytes and queue object size is 16,448 bytes. This excludes temporary clips, model workspace and operating-system overhead. It is not a total ESP32 RAM measurement.

## Live host integration

The live replay sent 116 feature requests from C++ to the actual INT8 runtime and verified zero input or score mismatches. The recorder then stored the same 24 complete recordings as the offline reference, with all payload bytes verified. The protocol exercises the complete host pipeline without supplying event labels to its decision logic.

All five converted INT8 models were also inspected. Their runtime tensor types are INT8 and INT32, with no floating-point tensors.

## Boundaries and remaining board work

- The event timestamps define the supplied windows. These experiments evaluate retention of previously identified clips; continuous event triggering needs separate verification.
- Only joint 1 was used. No-contact labels are inferred from distance to annotated events. The ten grouped trials are a pilot, with unknown generalization to other robots, tasks and operating conditions.
- The earlier 28,641-clip pre-cut dataset results remain exploratory. Related examples may cross its row-based split.
- All five neural-network fits reached their fixed 500-iteration limit. The exact trained models were kept for the paired conversion comparison.
- Inference median/p95 measurements in the per-fold CSV are host-only invocation times. They exclude preprocessing, input transfer, scheduling and record storage.
- The reusable C++ recorder and preprocessing run on the host, with fresh INT8 inference via a tested host subprocess protocol. Actual on-device INT8 inference, ESP-IDF/FreeRTOS integration, serial framing, peak RAM, flash, deadline testing and physical validation remain the next stage.

## Reproducibility

Per-fold CSV files and the selected deployment fixture are generated in results/trial_validation. The selected model is fold 1, fixed in advance for development. It is not a selection based on which fold scored highest.

Data and original methods: [prepared KUKA data](https://zenodo.org/records/6461868), [raw collision data](https://zenodo.org/records/21927431), [raw intentional contact data](https://zenodo.org/records/21941203), and [reference paper](https://doi.org/10.1109/TASE.2020.2997094).
