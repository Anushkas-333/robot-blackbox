"""Generate small explicitly synthetic sessions for a software-only pipeline smoke test."""
from pathlib import Path
import numpy as np
import csv
out=Path("results/motion_synthetic")
rng=np.random.default_rng(2027)
for label in ("normal","tap","vibration"):
    folder=out/label;folder.mkdir(exist_ok=True,parents=True)
    for trial in range(5):
        n=4200;t=np.arange(n)/200
        z=1+rng.normal(0,.008,n)
        if label=="tap":
            for index in (500,1700,2900):z[index:index+4]+=1.2+trial*.03
        elif label=="vibration":
            z[500:3800]+=.4*np.sin(2*np.pi*19*t[500:3800])
        with (folder/f"synthetic-{trial}.csv").open("w",newline="") as f:
            w=csv.writer(f);w.writerow(("sample_index","ax_g","ay_g","az_g","magnitude_g"))
            w.writerows(zip(range(n),np.zeros(n),np.zeros(n),z,abs(z)))
print("Synthetic session files generated for smoke testing only.")
