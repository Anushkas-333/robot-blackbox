# ESP32-S3 measurements

## Live sensing and motion inference

- [Session summary](motion_sessions.csv) lists all 15 recordings. The split is by session. Each development recording belongs to one of four validation folds.
- [Held-out predictions](motion_predictions.csv) contains 13 derived INT8 inputs, the three signed output scores and per-clip timing on the ESP32. Inputs are quantized features, not the full accelerometer signal.
- [Motion report](motion_results.json) includes held-out metrics, the separate six-cue trial, load checks and the model digest. Each live event ID is a sample index at 200 Hz. The label comes from the maximum signed score.
- [Torque retention](retention.json) compares the smaller model and the CNN over the same 116 torque clips. This is separate from the accelerometer experiment.

From the project root, run `python scripts/check_results.py` to recompute the headline counts and verify that the INT8 model matches its C++ header. The [testing guide](../TESTING.md) covers inference and hardware checks.

## Torque replay

- [Load tests](load_results.csv) include every run, including the original failures. Each row covers one 60-second USB replay. The load is a nominal task setting. Times cover preprocessing and model evaluation per complete trigger window.
- [Feature-model timing](features_timing.csv) and [CNN timing](cnn_timing.csv) report the first board comparison on the same 116 clips. The collision score is a signed INT8 value. The tensor arena measures model working memory only.
- [Recovery test](recovery.json) records a controlled reset after half a payload was written. The software restart was performed on the actual ESP32-S3.

See the [test log](../HARDWARE_TEST_LOG.md) for the firmware versions and [the chart](../board_load.png) for the comparison between the original and IRAM builds.
