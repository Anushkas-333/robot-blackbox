import numpy as np
import tensorflow as tf
from time import perf_counter

data = np.load("results/trained_model.npz")

def run_model(filename):
    interpreter = tf.lite.Interpreter(model_path=filename)
    interpreter.allocate_tensors()

    inp = interpreter.get_input_details()[0]
    out = interpreter.get_output_details()[0]

    scores = []
    timings = []

    for row in data["x_test"]:
        x = row.reshape(1, 5)

        if inp["dtype"] == np.int8:
            scale, zero = inp["quantization"]
            x = np.clip(
                np.round(x / scale + zero), -128, 127
            ).astype(np.int8)

        interpreter.set_tensor(inp["index"], x)

        start = perf_counter()
        interpreter.invoke()
        timings.append((perf_counter() - start) * 1000)

        output = interpreter.get_tensor(out["index"])

        if out["dtype"] == np.int8:
            scale, zero = out["quantization"]
            output = (output.astype(float) - zero) * scale

        scores.append(output[0, int(data["collision_index"])])

    print(filename)
    print("Median inference (ms):", np.median(timings[10:]))
    print("P95 inference (ms):", np.percentile(timings[10:], 95))

    return np.array(scores)


def saved_records(scores):
    saved = set()
    order = data["order"]

    for start in range(0, len(order), 20):
        batch = order[start:start + 20]
        ranked = sorted(batch, key=lambda i: scores[i], reverse=True)
        saved.update(ranked[:4])

    return saved


fp32 = run_model("results/float_model.tflite")
int8 = run_model("results/int8_model.tflite")

collisions = set(np.where(data["y_test"] == "collision")[0])

a = saved_records(fp32) & collisions
b = saved_records(int8) & collisions

print("FP32 retention:", 100 * len(a) / len(collisions))
print("INT8 retention:", 100 * len(b) / len(collisions))
print("Collisions lost after conversion:", len(a - b))
print("Collisions recovered after conversion:", len(b - a))
print("FP32 reference error:", np.max(
    np.abs(fp32 - data["reference_scores"])
))
replay = []

for position, record in enumerate(data["order"]):
    replay.append([
        position // 20,
        record,
        int8[record],
        int(data["y_test"][record] == "collision")
    ])

np.savetxt(
    "results/replay.txt",
    replay,
    fmt=["%d", "%d", "%.10g", "%d"]
)

print("Replay data exported!")