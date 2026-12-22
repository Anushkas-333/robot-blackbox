import pandas as pd
import matplotlib.pyplot as plt

data = pd.read_csv(
    "data/cls-joint-1.csv",
    header=None,
    nrows=5
)

signal = data.iloc[0]

plt.plot(signal)
plt.xlabel("Time (milliseconds)")
plt.ylabel("Torque (Nm)")
plt.title("Robot Collision Signal")
plt.grid()
plt.show()