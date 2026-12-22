import numpy as np
import tensorflow as tf
from pathlib import Path

data = np.load("results/trained_model.npz")

model = tf.keras.Sequential([
    tf.keras.Input(shape=(5,)),
    tf.keras.layers.Dense(16, activation="relu"),
    tf.keras.layers.Dense(8, activation="relu"),
    tf.keras.layers.Dense(3, activation="softmax")
])

model.set_weights([
    data["w0"], data["b0"],
    data["w1"], data["b1"],
    data["w2"], data["b2"]
])

# Convert to floating-point TFLite
converter = tf.lite.TFLiteConverter.from_keras_model(model)
float_model = converter.convert()

Path("results/float_model.tflite").write_bytes(float_model)

# Convert to INT8
def representative_dataset():
    for row in data["calibration"]:
        yield [row.reshape(1, 5)]

converter.optimizations = [tf.lite.Optimize.DEFAULT]
converter.representative_dataset = representative_dataset
converter.target_spec.supported_ops = [
    tf.lite.OpsSet.TFLITE_BUILTINS_INT8
]
converter.inference_input_type = tf.int8
converter.inference_output_type = tf.int8

int8_model = converter.convert()

Path("results/int8_model.tflite").write_bytes(int8_model)

print("Float model bytes:", len(float_model))
print("INT8 model bytes:", len(int8_model))