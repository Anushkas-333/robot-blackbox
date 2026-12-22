"""Export an original uncut trial to little-endian float32 for serial replay."""
from pathlib import Path
import argparse
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("trial",nargs="?",default="collision-03-15-12-53")
a=p.parse_args()
source=Path("results/stream_adaptive")/(a.trial+".npz")
if not source.exists():raise SystemExit("Unknown trial: "+str(source))
out=Path("results/board");out.mkdir(exist_ok=True,parents=True)
with np.load(source) as d:np.asarray(d["raw"],dtype="<f4").tofile(out/(a.trial+".f32"))
print(out/(a.trial+".f32"))
