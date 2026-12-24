# Board deployment assets

These are generated from predetermined fold 1, trained on eight of the ten original trials. The remaining two trials provide a repeatable 116-clip development fixture.

- model_int8.tflite and model_data.h hold the same full integer model.
- model_config.h specifies normalization, input scale and zero point, output scale and zero point, and the collision class index.
- info.json records the held-out trial IDs and expected selection counts.

The model input has five standardized features in this order: mean, standard deviation, RMS, peak-to-peak, maximum consecutive change. All calculations must use the training normalization constants. Convert the standardized input to int8 using the given scale and zero point and clamp to [-128, 127]. The output is an INT8 vector of three class scores. Sort by the collision score.

The ESP32-S3 firmware uses TensorFlow Lite Micro for both models. See [the hardware tests](../docs/HARDWARE_TEST_LOG.md) for the measured memory use, inference times, score differences and retained clips.
