"""Train the motion model using complete recordings as split units."""

import argparse
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import numpy as np
import tensorflow as tf

from cnn_experiment import header_bytes, infer
from motion_dataset import LABELS, features, load


def fit(raw, y):
    # Learn every preprocessing constant on this fold alone.
    mean = raw.mean(axis=0, dtype=np.float64)
    scale = raw.std(axis=0, dtype=np.float64)
    scale = np.where(scale > 1e-8, scale, 1.0)
    x = normalize(raw, mean, scale)
    tf.keras.backend.clear_session()
    tf.keras.utils.set_random_seed(2027)
    model = tf.keras.Sequential(
        [
            tf.keras.Input(shape=(x.shape[1],)),
            tf.keras.layers.Dense(16, activation="relu"),
            tf.keras.layers.Dense(8, activation="relu"),
            tf.keras.layers.Dense(3, activation="softmax"),
        ]
    )
    model.compile(optimizer=tf.keras.optimizers.Adam(0.003), loss="sparse_categorical_crossentropy")
    rng = np.random.default_rng(2027)
    weights = (len(y) / (3 * np.bincount(y, minlength=3)))[y].astype(np.float32)
    for _ in range(90):
        order = rng.permutation(len(y))
        for i in range(0, len(y), 16):
            ids = order[i : i + 16]
            model.train_on_batch(x[ids], y[ids], sample_weight=weights[ids])
    return model, mean, scale, x


def normalize(raw, mean, scale):
    return ((raw - mean).astype(np.float32) / scale).astype(np.float32)


def metrics(y, pred):
    mat = np.zeros((3, 3), int)
    np.add.at(mat, (y, pred), 1)
    denom = mat.sum(axis=0) + mat.sum(axis=1)
    return dict(
        confusion=mat.tolist(),
        accuracy=float(np.mean(y == pred)),
        correct=int(sum(y == pred)),
        total=len(y),
        macro_f1=float(np.mean(2 * mat.diagonal() / np.maximum(1, denom))),
    )


def select(variants, y, fold):
    scores = {}
    for name, raw in variants.items():
        results = np.full_like(y, -1)
        for k in range(4):
            dev = (fold >= 0) & (fold != k)
            val = fold == k
            net, mu, sd, _ = fit(raw[dev], y[dev])
            results[val] = net(normalize(raw[val], mu, sd), training=False).numpy().argmax(1)
        scores[name] = metrics(y[fold >= 0], results[fold >= 0])
        print("Development only", name, scores[name], flush=True)
    return max(scores, key=lambda k: scores[k]["macro_f1"]), scores


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", default="data/motion")
    p.add_argument("--out", default="results/motion")
    p.add_argument("--deploy", action="store_true", help="Export C++ headers for a firmware build.")
    a = p.parse_args()
    root, out = Path(a.data), Path(a.out)
    real = root.resolve() == Path("data/motion").resolve()
    if not real and (a.deploy or out.resolve() == Path("results/motion").resolve()):
        p.error("Use a separate --out and omit --deploy for non-production data.")
    out.mkdir(parents=True, exist_ok=True)
    groups, records, clips = load(root, check_logs=real)
    (out / "session_audit.json").write_text(json.dumps(groups, indent=2))
    y = np.array([r["target"] for r in records], np.int32)
    fold = np.array([r["fold"] for r in records])
    dev, test = fold >= 0, fold < 0
    variants = {
        key: np.array([features(clip, temporal) for clip in clips], np.float32)
        for key, temporal in (("original", False), ("temporal", True))
    }
    choice, scores = select(variants, y, fold)
    print("Frozen selection", choice, flush=True)
    raw = variants[choice]
    model, mean, scale, x = fit(raw[dev], y[dev])
    z = normalize(raw[test], mean, scale)
    model.save(out / "motion_fp32.keras")
    fp_pred = model(z, training=False).numpy().argmax(1)
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = lambda: ([row[None, :]] for row in x)
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = converter.inference_output_type = tf.int8
    blob = converter.convert()
    path = out / "motion_int8.tflite"
    path.write_bytes(blob)
    prediction, inputs, inp, output, ops = infer(path, z)
    if (
        inp["dtype"] != np.int8
        or output["dtype"] != np.int8
        or set(ops) - {"FULLY_CONNECTED", "SOFTMAX"}
    ):
        raise ValueError("Unsupported model for the TFLM resolver")
    s, zero = inp["quantization"]
    clips[test].astype("<f4").tofile(out / "test_clips.f32")
    inputs.tofile(out / "test_inputs.i8")
    prediction.tofile(out / "test_scores.i8")
    test_ids = np.flatnonzero(test)
    cases = [
        dict(
            records[idx],
            host_input=inputs[i].tolist(),
            scores=prediction[i].tolist(),
            host_prediction=int(prediction[i].argmax()),
        )
        for i, idx in enumerate(test_ids)
    ]
    (out / "test_cases.json").write_text(json.dumps(cases, indent=2))
    q = metrics(y[test], prediction.argmax(1))
    summary = dict(
        classes=LABELS,
        sessions=groups,
        seed=2027,
        train_windows=int(dev.sum()),
        model=choice,
        development_cv=scores,
        fp32_test=metrics(y[test], fp_pred),
        int8_test=q,
        confusion=q["confusion"],
        test_accuracy=q["accuracy"],
        operators=ops,
        model_bytes=len(blob),
        sha256=hashlib.sha256(blob).hexdigest(),
        mean=mean.tolist(),
        scale=scale.tolist(),
        input_quantization=[s, zero],
        output_quantization=list(output["quantization"]),
        tf_version=tf.__version__,
    )
    (out / "metrics.json").write_text(json.dumps(summary, indent=2))
    print("INT8 held-out sessions", q, "bytes", len(blob), "ops", ops, flush=True)
    if a.deploy:
        assets = Path("firmware_assets")
        (assets / "motion_int8.tflite").write_bytes(blob)
        (assets / "motion_model.h").write_text(header_bytes("motion_data", blob))
        config = (
            "#pragma once\n"
            + ("#define BLACKBOX_TEMPORAL 1\n" if choice == "temporal" else "")
            + f"inline constexpr double motion_mean[{len(mean)}]={{"
            + ",".join(map(str, mean))
            + "};\n"
            + f"inline constexpr double motion_scale[{len(scale)}]={{"
            + ",".join(map(str, scale))
            + "};\n"
            + f"inline constexpr float motion_input_scale={s:.12g}f;\n"
            f"inline constexpr int motion_input_zero={zero};\n"
            "inline constexpr int motion_target_output=1;\n"
        )
        (assets / "motion_config.h").write_text(config)


if __name__ == "__main__":
    main()
