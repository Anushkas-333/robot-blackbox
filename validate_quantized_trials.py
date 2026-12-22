"""Paired FP32/INT8 experiments on whole-trial held-out folds."""
from pathlib import Path
from time import perf_counter_ns
import csv
import json
import numpy as np
import tensorflow as tf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "trial_validation"
FIX = OUT / "board_fixture"
FIX.mkdir(exist_ok=True)
SLOTS = (1, 2, 4, 8, 12)


def convert_models(data):
    model = tf.keras.Sequential([
        tf.keras.Input(shape=(5,)), tf.keras.layers.Dense(16, activation="relu"),
        tf.keras.layers.Dense(8, activation="relu"), tf.keras.layers.Dense(3, activation="softmax")
    ])
    model.set_weights([data[k] for k in ("w0", "b0", "w1", "b1", "w2", "b2")])
    fp = tf.lite.TFLiteConverter.from_keras_model(model).convert()
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = lambda: ([row.reshape(1, 5)] for row in data["calibration"])
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8
    return fp, converter.convert()


def make_runner(model_bytes):
    interpreter = tf.lite.Interpreter(model_content=model_bytes, num_threads=1)
    interpreter.allocate_tensors()
    inp, out = interpreter.get_input_details()[0], interpreter.get_output_details()[0]
    return interpreter, inp, out


def encode_rows(rows, inp):
    if inp["dtype"] == np.int8:
        scale, zero = inp["quantization"]
        return np.clip(np.rint(rows / scale + zero), -128, 127).astype(np.int8)
    return rows.astype(np.float32)


def run(runner, rows):
    interpreter, inp, out = runner
    encoded = encode_rows(rows, inp)
    def infer(row):
        interpreter.set_tensor(inp["index"], row.reshape(1, 5))
        start = perf_counter_ns()
        interpreter.invoke()
        elapsed = (perf_counter_ns() - start) / 1e6
        result = interpreter.get_tensor(out["index"])[0]
        if out["dtype"] == np.int8:
            scale, zero = out["quantization"]
            result = (result.astype(np.int32) - zero) * scale
        return result, elapsed
    for i in range(min(10, len(encoded))):
        infer(encoded[i])
    pairs = [infer(row) for row in encoded]
    return np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])


def selections(order, scores, slots):
    saved = []
    for start in range(0, len(order), 20):
        batch = order[start:start + 20]
        selected = batch[-slots:] if scores is None else sorted(batch, key=lambda i: scores[i], reverse=True)[:slots]
        saved.extend(int(i) for i in selected)
    return set(saved)


def features(x):
    return np.column_stack([
        np.mean(x, axis=1), np.std(x, axis=1),
        np.sqrt(np.mean(x**2, axis=1)), np.ptp(x, axis=1),
        np.max(np.abs(np.diff(x, axis=1)), axis=1)
    ])


def write_csv(name, rows):
    with (OUT / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def header_array(name, values):
    vals = ", ".join(format(float(v), ".17g") for v in values)
    return f"inline constexpr double {name}[5] = {{{vals}}};"


rows, memory_rows, fault_rows = [], [], []
for fold in range(5):
    data = np.load(OUT / f"raw_fold_{fold}.npz")
    float_model, int_model = convert_models(data)
    (OUT / f"fold_{fold}_fp32.tflite").write_bytes(float_model)
    (OUT / f"fold_{fold}_int8.tflite").write_bytes(int_model)
    fp_runner, int_runner = make_runner(float_model), make_runner(int_model)
    assert int_runner[1]["dtype"] == int_runner[2]["dtype"] == np.int8
    fp, fp_time = run(fp_runner, data["x_test"])
    quant, q_time = run(int_runner, data["x_test"])
    assert np.max(np.abs(fp - data["reference_probs"])) < 1e-4
    y, order = data["y_test"], data["order"]
    collision_idx = int(data["collision_index"])
    truth = set(np.flatnonzero(y == "collision").tolist())
    fp_class = data["classes"][np.argmax(fp, axis=1)]
    q_class = data["classes"][np.argmax(quant, axis=1)]
    fp_scores, q_scores = fp[:, collision_idx], quant[:, collision_idx]
    record = {"fold": fold+1, "clips": len(y), "collisions": len(truth),
              "fp32_correct": int(np.sum(fp_class == y)), "int8_correct": int(np.sum(q_class == y)),
              "changed_predictions": int(np.sum(fp_class != q_class)),
              "fp32_bytes": len(float_model), "int8_bytes": len(int_model),
              "fp32_median_invoke_ms": float(np.median(fp_time)),
              "int8_median_invoke_ms": float(np.median(q_time)),
              "fp32_p95_invoke_ms": float(np.percentile(fp_time, 95)),
              "int8_p95_invoke_ms": float(np.percentile(q_time, 95)),
              "max_reference_error": float(np.max(np.abs(fp - data["reference_probs"])))}
    rows.append(record)
    for slots in SLOTS:
        a, b = selections(order, fp_scores, slots) & truth, selections(order, q_scores, slots) & truth
        latest = selections(order, None, slots) & truth
        peak = selections(order, data["x_test"][:, 4], slots) & truth
        ideal = sum(min(slots, len(set(order[i:i+20]) & truth)) for i in range(0, len(order), 20))
        memory_rows.append({"fold": fold+1, "slots": slots, "total_collisions": len(truth),
                            "latest": len(latest), "peak": len(peak), "fp32": len(a),
                            "int8": len(b), "ideal": ideal, "lost_after_quantization": len(a-b),
                            "recovered_after_quantization": len(b-a)})
    rng = np.random.default_rng(100 + fold)
    affected = rng.choice(len(y), size=int(len(y)*0.2), replace=False)
    starts = rng.integers(1, 769, size=len(affected))
    for gap in (0, 8, 32, 128, 256):
        scores = q_scores.copy()
        if gap:
            damaged = data["raw_test"][affected].copy()
            for i, start in enumerate(starts):
                damaged[i, start:start+gap] = damaged[i, start-1]
            scaled = features(damaged)
            scaled -= data["mean"]
            scaled /= data["scale"]
            probs, _ = run(int_runner, scaled)
            scores[affected] = probs[:, collision_idx]
        kept = selections(order, scores, 4) & truth
        fault_rows.append({"fold": fold+1,"gap_samples": gap,"affected_clips": len(affected) if gap else 0,
                           "total_collisions": len(truth),"retained": len(kept)})
    if fold == 0:
        # Preselected first fold for the on-board development fixture.
        inp, out = int_runner[1:]
        in_scale, in_zero = inp["quantization"]
        out_scale, out_zero = out["quantization"]
        (FIX / "model_int8.tflite").write_bytes(int_model)
        model_values = ",\n    ".join(", ".join(f"0x{v:02x}" for v in int_model[i:i+16]) for i in range(0,len(int_model),16))
        (FIX / "model_data.h").write_text(
            "#pragma once\n#include <cstddef>\n#include <cstdint>\nalignas(16) inline constexpr uint8_t model_data[] = {\n    "
            + model_values + "\n};\ninline constexpr size_t model_data_size = sizeof(model_data);\n", encoding="utf-8")
        config = [
            "#pragma once", header_array("feature_mean",data["mean"]),
            header_array("feature_scale",data["scale"]),
            f"inline constexpr float input_scale = {in_scale:.17g}f;",
            f"inline constexpr int input_zero = {in_zero};",
            f"inline constexpr float output_scale = {out_scale:.17g}f;",
            f"inline constexpr int output_zero = {out_zero};",
            f"inline constexpr int collision_output = {collision_idx};"
        ]
        (FIX / "model_config.h").write_text("\n".join(config)+"\n",encoding="utf-8")
        data["raw_test"].astype("<f4").tofile(FIX / "raw_clips.f32")
        encode_rows(data["x_test"], inp).tofile(FIX / "reference_inputs.i8")
        raw_scores = np.clip(np.rint(q_scores / out_scale + out_zero),-128,127).astype(int)
        with (FIX / "replay.txt").open("w") as stream:
            for j, index in enumerate(order):
                stream.write(f"{j//20} {index} {raw_scores[index]} {int(index in truth)}\n")
        expected = selections(order, q_scores, 4)
        (FIX / "expected_ids.txt").write_text("\n".join(str(i) for i in sorted(expected))+"\n")
        (FIX / "info.json").write_text(json.dumps({"fold": 1,"held_out_trials": sorted(set(data["test_groups"])),
            "clips":len(y),"collision_clips":len(truth),"expected_collision_retained":len(expected & truth),
            "expected_retained":len(expected),"score_source":"Actual host TFLite INT8 inference"},
            indent=2), encoding="utf-8")
    print(f"Fold {fold+1}: FP32 {record['fp32_correct']}/{len(y)}, INT8 {record['int8_correct']}/{len(y)}",flush=True)

write_csv("quantization_by_fold.csv", rows)
write_csv("retention_by_fold.csv", memory_rows)
write_csv("fault_by_fold.csv", fault_rows)
print("Completed all grouped FP32/INT8 experiments.")

