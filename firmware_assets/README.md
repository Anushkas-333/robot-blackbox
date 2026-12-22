# Board deployment assets

These are generated from predetermined fold 1, trained on eight of the ten original trials. The remaining two trials provide a repeatable 116-clip development fixture.

- model_int8.tflite and model_data.h hold the same full integer model.
- model_config.h specifies normalization, input scale and zero point, output scale and zero point, and the collision class index.
- info.json records the held-out trial IDs and expected selection counts.

The model input has five standardized features in this order: mean, standard deviation, RMS, peak-to-peak, maximum consecutive change. All calculations must use the training normalization constants. Convert the standardized input to int8 using the given scale and zero point and clamp to [-128, 127]. The output is an INT8 vector of three class scores. Sort by the collision score.

When an ESP32-S3 is available, integrate TensorFlow Lite Micro with ESP-IDF, the feature extractor, and the recorder core. Use the replay fixture to compare board inputs, model outputs, and retained IDs against the host results. Measure actual tensor arena allocation, total RAM, flash, serial throughput and missed processing deadlines. Choose the board-side queue depth based on those measurements; the host queue object size is illustrative.

The firmware has not been built or run on an ESP32 yet.

