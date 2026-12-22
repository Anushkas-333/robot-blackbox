import numpy as np
import pandas as pd

clips = []

for name in ["cls", "ctc", "fre"]:
    data = pd.read_csv(
        f"data/{name}-joint-1.csv",
        header=None,
        dtype="float32"
    ).to_numpy()

    split = int(len(data) * 0.7)
    clips.append(data[split:])

all_clips = np.concatenate(clips)

all_clips.tofile("results/replay_clips.f32")

print("Exported recordings:", all_clips.shape)
print("Bytes per recording:", all_clips[0].nbytes)