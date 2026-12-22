import numpy as np

x = np.fromfile(
    "results/replay_clips.f32", dtype=np.float32
).reshape(-1, 1024)

features = np.column_stack([
    np.mean(x, axis=1),
    np.std(x, axis=1),
    np.sqrt(np.mean(x**2, axis=1)),
    np.ptp(x, axis=1),
    np.max(np.abs(np.diff(x, axis=1)), axis=1)
])

features.astype(np.float32).tofile(
    "results/reference_features.f32"
)

print("Reference features:", features.shape)