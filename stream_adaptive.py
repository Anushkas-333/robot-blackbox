"""Training-fold-only trigger tuning, with a false-trigger ceiling."""
from pathlib import Path
import csv,json,subprocess,os,shutil
from scipy.io import loadmat
import numpy as np
from tempfile import TemporaryDirectory
from stream_prepare import match
OUT=Path("results/stream_adaptive")
GRID=[(t,s,m) for s in (8,32,128) for t in (.35,.5,.7,1.,1.2,1.5,1.8) for m in (0,3,5,8)]
FALSE_CAP=100.0
def main():
    OUT.mkdir(exist_ok=True,parents=True)
    if os.name=="nt":
        os.environ["PATH"]=r"C:\msys64\ucrt64\bin"+os.pathsep+os.environ["PATH"]
    exe=OUT/("find_events.exe" if os.name=="nt" else "find_events")
    subprocess.run([shutil.which("g++") or "g++","-std=c++17","-O2","-Wall","-Wextra","edge/find.cpp","-o",str(exe)],check=True)
    trials={}
    with TemporaryDirectory(dir=OUT) as tmp:
        for p in sorted(Path("data/raw_data").rglob("JK_moments.mat")):
            label=p.relative_to("data/raw_data").parts[0]
            name=label+"-"+p.parent.name
            x=np.asarray(loadmat(p.parent/"JK_MsrExtTrq.mat")["MsrExtTrq"][1],dtype="<f4")
            a=loadmat(p)["JK_moments"].ravel().astype(int)-1
            assert np.isfinite(x).all()
            raw=Path(tmp)/"signal.f32"
            x.tofile(raw)
            lines=subprocess.check_output([str(exe),str(raw),*[f"{t}:{s}:{m}" for t,s,m in GRID]],text=True)
            groups=[[] for _ in GRID]
            for line in lines.splitlines():
                k,t,*f=line.split()
                groups[int(k)].append([int(t),list(map(float,f))])
            for g in groups:
                for e,m in zip(g,match([e[0] for e in g],a)):
                    e.append(m)
                    assert e[0]>=256 and e[0]+768<=len(x)
            trials[name]=(x,a,groups)
    splits=list(csv.DictReader(open("results/trial_validation/trial_splits.csv",encoding="utf8")))
    manifest=[]
    for fold,r in enumerate(splits):
        test=[r["collision_trial"],r["contact_trial"]]
        train=[(n,*v) for n,v in trials.items() if n not in test]
        hours=sum(len(x) for n,x,a,g in train)/3_600_000
        ncoll=sum(len(a) for n,x,a,g in train if n.startswith("collision"))
        total=sum(len(a) for n,x,a,g in train)
        def objective(k):
            fp=sum(e[2]<0 for n,x,a,g in train for e in g[k])/hours
            hit=sum(e[2]>=0 for n,x,a,g in train if n.startswith("collision") for e in g[k])
            all_hit=sum(e[2]>=0 for n,x,a,g in train for e in g[k])
            # Prefer configurations below the false-trigger ceiling, among those maximize collision recall.
            return (fp<=FALSE_CAP, hit/ncoll if fp<=FALSE_CAP else -fp, all_hit/total, -fp)
        best=max(range(len(GRID)),key=objective)
        threshold,span,multiplier=GRID[best]
        print(f"Fold {fold+1}: {GRID[best]} training objective {objective(best)}")
        for name in test:
            x,a,g=trials[name]; events=g[best]
            np.savez(OUT/(name+".npz"),raw=x,annotations=a,
                     times=np.array([e[0] for e in events],dtype=int),
                     matches=np.array([e[2] for e in events],dtype=int),
                     features=np.array([e[1] for e in events],dtype=np.float32).reshape(-1,5))
            manifest.append(dict(name=name,fold=fold,threshold=threshold,span=span,multiplier=multiplier))
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2))
    m=manifest[0]
    Path("firmware_assets/trigger.h").write_text(f'#pragma once\ninline constexpr float trigger_nm = {m["threshold"]:.6f}f;\ninline constexpr int trigger_span = {m["span"]};\ninline constexpr float trigger_multiplier = {m["multiplier"]:.6f}f;\n')
if __name__=="__main__":main()
