import numpy as np
import tensorflow as tf

data = np.load("results/trained_model.npz")
clips = np.fromfile(
    "results/replay_clips.f32", dtype=np.float32
).reshape(-1, 1024)

replay = np.loadtxt("results/replay.txt")
clean_scores = np.zeros(len(clips))
clean_scores[replay[:, 1].astype(int)] = replay[:, 2]

interpreter = tf.lite.Interpreter(
    model_path="results/int8_model.tflite"
)
interpreter.allocate_tensors()

inp = interpreter.get_input_details()[0]
out = interpreter.get_output_details()[0]

input_scale, input_zero = inp["quantization"]
output_scale, output_zero = out["quantization"]

rng = np.random.default_rng(42)
affected = rng.choice(
    len(clips), size=int(len(clips) * 0.2), replace=False
)
starts = rng.integers(1, 769, size=len(affected))

labels = data["y_test"] == "collision"
order = data["order"]

def retention(scores):
    saved = []

    for start in range(0, len(order), 20):
        batch = order[start:start + 20]
        saved.extend(sorted(
            batch, key=lambda i: scores[i], reverse=True
        )[:4])

    return 100 * labels[saved].sum() / labels.sum()

print(f"Clean retention: {retention(clean_scores):.2f}%")

for gap in [8, 32, 128, 256]:
    damaged = clips[affected].copy()

    # Replace missing samples with the last available value
    for i, start in enumerate(starts):
        damaged[i, start:start + gap] = damaged[i, start - 1]

    features = np.column_stack([
        np.mean(damaged, axis=1),
        np.std(damaged, axis=1),
        np.sqrt(np.mean(damaged**2, axis=1)),
        np.ptp(damaged, axis=1),
        np.max(np.abs(np.diff(damaged, axis=1)), axis=1)
    ])

    features = ((features - data["mean"]) / data["scale"]).astype(np.float32)

    scores = clean_scores.copy()

    for record_id, row in zip(affected, features):
        x = np.clip(
            np.round(row / input_scale + input_zero),
            -128, 127
        ).astype(np.int8).reshape(1, 5)

        interpreter.set_tensor(inp["index"], x)
        interpreter.invoke()

        output = interpreter.get_tensor(out["index"])[0]
        score = int(output[int(data["collision_index"])])

        scores[record_id] = (score - output_zero) * output_scale

    print(f"Gap: {gap} samples | Retention: {retention(scores):.2f}%")