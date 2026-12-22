"""Five-fold validation split by original robot trial."""
from pathlib import Path
import csv
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.metrics import classification_report, accuracy_score

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "trial_validation"
OUT.mkdir(parents=True, exist_ok=True)
data = np.load(ROOT / "results" / "raw_trial_dataset.npz")
x, y, groups = data["signals"], data["labels"], data["groups"]
X = np.column_stack([
    np.mean(x, axis=1), np.std(x, axis=1),
    np.sqrt(np.mean(x**2, axis=1)), np.ptp(x, axis=1),
    np.max(np.abs(np.diff(x, axis=1)), axis=1)
])
collision_groups = sorted(g for g in set(groups) if g.startswith("collision"))
contact_groups = sorted(g for g in set(groups) if g.startswith("contact"))
assert len(collision_groups) == len(contact_groups) == 5
predictions = np.empty_like(y)
test_counts = np.zeros(len(y), dtype=int)
split_rows = []

for fold, (collision_group, contact_group) in enumerate(zip(collision_groups, contact_groups)):
    held_out = [collision_group, contact_group]
    test = np.isin(groups, held_out)
    train = ~test
    assert not set(groups[train]) & set(groups[test])
    assert set(y[train]) == set(y[test]) == {"collision", "contact", "normal"}
    test_counts[test] += 1
    network = make_pipeline(StandardScaler(), MLPClassifier(
        hidden_layer_sizes=(16, 8), max_iter=500, random_state=42
    ))
    network.fit(X[train], y[train])
    predictions[test] = network.predict(X[test])
    scaler, mlp = network.steps[0][1], network.steps[1][1]
    order = np.random.default_rng(42 + fold).permutation(test.sum())
    np.savez(
        OUT / f"raw_fold_{fold}.npz",
        w0=mlp.coefs_[0], b0=mlp.intercepts_[0],
        w1=mlp.coefs_[1], b1=mlp.intercepts_[1],
        w2=mlp.coefs_[2], b2=mlp.intercepts_[2],
        mean=scaler.mean_, scale=scaler.scale_,
        calibration=scaler.transform(X[train]).astype(np.float32),
        x_test=scaler.transform(X[test]).astype(np.float32),
        raw_test=x[test], y_test=y[test], test_groups=groups[test],
        classes=network.classes_, reference_probs=network.predict_proba(X[test]),
        collision_index=list(network.classes_).index("collision"), order=order
    )
    split_rows.append([fold + 1, *held_out, train.sum(), test.sum(),
                       accuracy_score(y[test], predictions[test]), mlp.n_iter_])
    print(f"Fold {fold+1}: held out {held_out}; {test.sum()} clips; "
          f"accuracy {accuracy_score(y[test], predictions[test]):.3f}", flush=True)
assert np.all(test_counts == 1)
with (OUT / "trial_splits.csv").open("w", newline="") as stream:
    writer = csv.writer(stream)
    writer.writerow(["fold", "collision_trial", "contact_trial", "train_clips", "test_clips", "accuracy", "training_iterations"])
    writer.writerows(split_rows)
report = classification_report(y, predictions, digits=4, zero_division=0)
print(report)
(OUT / "classification_report.txt").write_text(report, encoding="utf-8")

