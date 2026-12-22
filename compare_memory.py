import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

data = np.load("results/trained_model.npz")
results = pd.read_csv("results/memory_sweep.csv")

order = data["order"]
labels = data["y_test"] == "collision"
peak = data["x_test"][:, 4]
fp32 = data["reference_scores"]

for method in ["Latest", "Peak", "FP32", "Ideal"]:
    percentages = []

    for capacity in results["Slots"]:
        count = 0

        for start in range(0, len(order), 20):
            batch = order[start:start + 20]

            if method == "Latest":
                selected = batch[-capacity:]
            elif method == "Peak":
                selected = sorted(
                    batch, key=lambda i: peak[i], reverse=True
                )[:capacity]
            elif method == "FP32":
                selected = sorted(
                    batch, key=lambda i: fp32[i], reverse=True
                )[:capacity]
            else:
                count += min(capacity, labels[batch].sum())
                continue

            count += labels[selected].sum()

        percentages.append(100 * count / labels.sum())

    plt.plot(
        results["Buffer bytes"] / 1024,
        percentages,
        marker="o",
        label=method
    )

plt.plot(
    results["Buffer bytes"] / 1024,
    results["Retention (%)"],
    marker="o",
    label="INT8 C++ recorder"
)

plt.xlabel("Recorder buffer memory (KiB)")
plt.ylabel("Collision retention (%)")
plt.title("Comparison of Incident Recording Methods")
plt.legend()
plt.grid()
plt.savefig("results/memory_comparison.png", dpi=200)
plt.show()