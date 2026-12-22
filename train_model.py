import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import classification_report

def extract_features(filename):
    x = pd.read_csv(filename, header=None, dtype="float32").to_numpy()

    return np.column_stack([
        np.mean(x, axis=1),
        np.std(x, axis=1),
        np.sqrt(np.mean(x**2, axis=1)),
        np.ptp(x, axis=1),
        np.max(np.abs(np.diff(x, axis=1)), axis=1)
    ])

files = {
    "collision": "data/cls-joint-1.csv",
    "contact": "data/ctc-joint-1.csv",
    "normal": "data/fre-joint-1.csv"
}

X_train, y_train = [], []
X_test, y_test = [], []

for label, filename in files.items():
    features = extract_features(filename)
    split = int(len(features) * 0.7)

    X_train.extend(features[:split])
    y_train.extend([label] * split)

    X_test.extend(features[split:])
    y_test.extend([label] * (len(features) - split))

model = DecisionTreeClassifier(max_depth=5, random_state=42)
model.fit(X_train, y_train)

predictions = model.predict(X_test)

print(classification_report(y_test, predictions))
X_test = np.array(X_test)
y_test = np.array(y_test)

collision_index = list(model.classes_).index("collision")
ai_scores = model.predict_proba(X_test)[:, collision_index]
peak_scores = X_test[:, 4]

def retain_top(records, scores, capacity=4):
    saved = []

    for record in records:
        saved.append(record)
        saved.sort(key=lambda i: scores[i], reverse=True)

        if len(saved) > capacity:
            saved.pop()

    return saved

order = np.random.default_rng(42).permutation(len(y_test))

counts = {"Latest": 0, "Peak": 0, "AI": 0, "Ideal": 0}
total_collisions = 0

for start in range(0, len(order), 20):
    batch = order[start:start + 20]
    collisions = np.sum(y_test[batch] == "collision")
    total_collisions += collisions

    choices = {
        "Latest": batch[-4:],
        "Peak": retain_top(batch, peak_scores),
        "AI": retain_top(batch, ai_scores)
    }

    for method, saved in choices.items():
        counts[method] += np.sum(y_test[saved] == "collision")

    counts["Ideal"] += min(4, collisions)

for method, count in counts.items():
    print(f"{method}: {100 * count / total_collisions:.2f}% retained")
    from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

network = make_pipeline(
    StandardScaler(),
    MLPClassifier(
        hidden_layer_sizes=(16, 8),
        max_iter=150,
        random_state=42
    )
)

network.fit(X_train, y_train)

index = list(network.classes_).index("collision")
float_scores = network.predict_proba(X_test)[:, index]

rounded_scores = np.clip(
    np.round(float_scores * 256), 0, 255
) / 256

float_saved = 0
rounded_saved = 0

for start in range(0, len(order), 20):
    batch = order[start:start + 20]

    a = retain_top(batch, float_scores)
    b = retain_top(batch, rounded_scores)

    float_saved += np.sum(y_test[a] == "collision")
    rounded_saved += np.sum(y_test[b] == "collision")

print("Original neural network:",
      100 * float_saved / total_collisions)

print("Rounded AI scores:",
      100 * rounded_saved / total_collisions)
scaler = network.named_steps["standardscaler"]
mlp = network.named_steps["mlpclassifier"]

train_scaled = scaler.transform(X_train).astype(np.float32)
test_scaled = scaler.transform(X_test).astype(np.float32)

rng = np.random.default_rng(42)
calibration = train_scaled[rng.choice(len(train_scaled), 512, replace=False)]

np.savez(
    "results/trained_model.npz",
    w0=mlp.coefs_[0], b0=mlp.intercepts_[0],
    w1=mlp.coefs_[1], b1=mlp.intercepts_[1],
    w2=mlp.coefs_[2], b2=mlp.intercepts_[2],
    mean=scaler.mean_, scale=scaler.scale_,
    calibration=calibration,
    x_test=test_scaled,
    y_test=y_test,
    order=order,
    collision_index=index,
    reference_scores=float_scores
)
scaler = network.named_steps["standardscaler"]
mlp = network.named_steps["mlpclassifier"]

train_scaled = scaler.transform(X_train).astype(np.float32)
test_scaled = scaler.transform(X_test).astype(np.float32)

np.savez(
    "results/trained_model.npz",
    w0=mlp.coefs_[0], b0=mlp.intercepts_[0],
    w1=mlp.coefs_[1], b1=mlp.intercepts_[1],
    w2=mlp.coefs_[2], b2=mlp.intercepts_[2],
    mean=scaler.mean_, scale=scaler.scale_,
    calibration=train_scaled[::40],
    x_test=test_scaled,
    y_test=y_test,
    order=order,
    collision_index=index,
    reference_scores=float_scores
)

print("Model successfully exported!")