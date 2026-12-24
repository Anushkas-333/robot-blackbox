# ESP32-S3 measurements

- [Load tests](load_results.csv) include every run, including the original failures. Each row covers one 60-second USB replay. The load is a nominal task setting. Times cover preprocessing and model evaluation per complete trigger window.
- [Feature-model timing](features_timing.csv) and [CNN timing](cnn_timing.csv) report the first board comparison on the same 116 clips. The collision score is a signed INT8 value. The tensor arena measures model working memory only.
- [Recovery test](recovery.json) records a controlled reset after half a payload was written. The software restart was performed on the actual ESP32-S3.

See the [test log](../HARDWARE_TEST_LOG.md) for the firmware versions and [the chart](../board_load.png) for the comparison between the original and IRAM builds.
