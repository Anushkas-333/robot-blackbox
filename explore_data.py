import pandas as pd

data = pd.read_csv("data/cls-joint-1.csv", header=None, nrows=5)

print(data.shape)
print(data.iloc[0, :10])