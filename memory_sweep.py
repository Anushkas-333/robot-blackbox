import subprocess
import re
import pandas as pd
import matplotlib.pyplot as plt

results = []

for slots in [1, 2, 4, 8, 12]:
    subprocess.run([
        "g++", "-std=c++17", "-O2", "-static",
        f"-DSLOT_COUNT={slots}",
        "payload_recorder.cpp",
        "-o", "payload_recorder.exe"
    ], check=True)

    output = subprocess.check_output(
        [r".\payload_recorder.exe"],
        text=True
    )

    retention = float(
        re.search(r"Retention: ([\d.]+)%", output).group(1)
    )

    memory = int(
        re.search(r"Recorder buffer memory: (\d+)", output).group(1)
    )

    results.append([slots, memory, retention])

df = pd.DataFrame(
    results,
    columns=["Slots", "Buffer bytes", "Retention (%)"]
)

print(df)

df.to_csv("results/memory_sweep.csv", index=False)

plt.plot(
    df["Buffer bytes"] / 1024,
    df["Retention (%)"],
    marker="o"
)

plt.xlabel("Recorder buffer memory (KiB)")
plt.ylabel("Collision retention (%)")
plt.title("Memory vs Collision Retention")
plt.grid()
plt.savefig("results/memory_sweep.png")
plt.show()