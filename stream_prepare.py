"""Scan uncut signals in C++. Fit trigger on the other eight trials only."""
from pathlib import Path
import csv, json, subprocess, os, shutil
from scipy.io import loadmat
import numpy as np
from tempfile import TemporaryDirectory

OUT=Path("results/stream")
GRID=[(t,s) for s in (8,32,64,128,256) for t in (.25,.35,.5,.6,.8,1.,1.2,1.5,1.8,2.,2.5,3.)]
TOLERANCE=200  # samples on either side of one annotation
def match(times, annotations):
    left=set(map(int,annotations))
    result=[]
    for t in times:
        near=min(left,key=lambda a:abs(a-t),default=None)
        if near is not None and abs(near-t)<=TOLERANCE:
            left.remove(near)
            result.append(near)
        else:
            result.append(-1)
    return result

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
            assert np.isfinite(x).all() and np.all(np.diff(a)>2*TOLERANCE)
            raw=Path(tmp)/"signal.f32"
            x.tofile(raw)
            lines=subprocess.check_output([str(exe),str(raw),*[f"{t}:{s}" for t,s in GRID]],text=True)
            groups=[[] for t in GRID]
            for line in lines.splitlines():
                k,t,*f=line.split()
                groups[int(k)].append([int(t),list(map(float,f))])
            for g in groups:
                for e,m in zip(g,match([e[0] for e in g],a)):
                    e.append(m)
                    clip=x[e[0]-256:e[0]+768]
                    assert len(clip)==1024
                    np.testing.assert_allclose(e[1][0],clip.mean(dtype=np.float64),atol=1e-6)
            trials[name]=(x,a,groups)
    splits=list(csv.DictReader(open("results/trial_validation/trial_splits.csv",encoding="utf8")))
    assert len(trials)==10 and len(splits)==5
    used=set()
    manifest=[]
    for fold,r in enumerate(splits):
        test=[r["collision_trial"],r["contact_trial"]]
        assert used.isdisjoint(test)
        used.update(test)
        train=[v for n,v in trials.items() if n not in test]
        def f1(k):
            tp=sum(e[2]>=0 for x,a,g in train for e in g[k])
            return 2*tp/sum(len(a)+len(g[k]) for x,a,g in train)
        best=max(range(len(GRID)),key=f1)
        print(f"Fold {fold+1}: {GRID[best]} Nm, training F1 {f1(best):.3f}")
        for name in test:
            x,a,g=trials[name]
            events=g[best]
            for t,f,m in events:
                assert 0<=t-256 and t+768<=len(x)
            np.savez(OUT/(name+".npz"),raw=x,annotations=a,
                     times=np.array([e[0] for e in events],dtype=int),
                     matches=np.array([e[2] for e in events],dtype=int),
                     features=np.array([e[1] for e in events],dtype=np.float32).reshape(-1,5))
            manifest.append(dict(name=name,fold=fold,threshold=GRID[best][0],span=GRID[best][1],train_f1=f1(best)))
    assert used==set(trials)
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2))
    Path("firmware_assets/trigger.h").write_text("#pragma once\ninline constexpr float trigger_nm = "+str(float(manifest[0]["threshold"]))+"f;\ninline constexpr int trigger_span = "+str(manifest[0]["span"])+";\n")
if __name__=="__main__":main()

