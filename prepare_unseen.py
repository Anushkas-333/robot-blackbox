"""Prepare independent raw KUKA trials from checksum-verified archives on D:.
The frozen development model and trigger are never trained on these files.
"""
import argparse,json,subprocess,os,shutil,csv,re,hashlib
from pathlib import Path,PurePosixPath
import numpy as np
from scipy.io import loadmat
from stream_prepare import match
from tempfile import TemporaryDirectory
def features(x):
    d=x.astype(np.float64)
    return np.asarray((d.mean(),d.std(),np.sqrt((d*d).mean()),np.ptp(x),np.max(np.abs(np.diff(x)))),dtype=np.float32)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--data",default=r"D:\robot-blackbox-tools\unseen");p.add_argument("--subset",choices=("all","collision"),default="all");p.add_argument("--allow-missing",action="store_true");a=p.parse_args()
    root=Path(a.data);out=root/("prepared" if a.subset=="all" else "prepared_collision");out.mkdir(exist_ok=True)
    freeze=Path("firmware_assets/trigger.h").read_text()
    threshold=float(re.search(r"trigger_nm = ([\d.]+)f",freeze)[1])
    span=int(re.search(r"trigger_span = (\d+)",freeze)[1])
    multiplier=float(re.search(r"trigger_multiplier = ([\d.]+)f",freeze)[1])
    config=f"{threshold}:{span}:{multiplier}"
    exe=Path("results/stream_adaptive/find_events.exe" if os.name=="nt" else "results/stream_adaptive/find_events").resolve()
    if os.name=="nt":os.environ["PATH"]=r"C:\msys64\ucrt64\bin"+os.pathsep+os.environ["PATH"]
    # Freeze checksums before inspecting new samples.
    files=["firmware_assets/model_data.h","firmware_assets/cnn_model.h","firmware_assets/trigger.h",
           "results/trial_validation/fold_0_int8.tflite","results/cnn/fold_0_int8.tflite"]
    hashes={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files}
    known=set(np.load("results/raw_trial_dataset.npz")["groups"].astype(str))
    records=[]
    seen=set()
    cache=root/"prepared_collision"
    cached=json.loads((cache/"manifest.json").read_text()) if a.subset=="all" and (cache/"manifest.json").exists() else None
    if cached and cached["frozen_hashes"]!=hashes:raise ValueError("Cached collision model changed")
    expected=json.loads((root/"manifest.json").read_text(encoding="utf-8-sig"))
    for item in expected:
        archive=root/item["key"]
        if a.subset!="all" and not archive.name.startswith(a.subset):continue
        if not archive.exists():
            if a.allow_missing:continue
            raise FileNotFoundError(archive)
        if archive.stat().st_size!=item["size"]:raise ValueError("Archive size mismatch")
        md5=hashlib.md5()
        with archive.open("rb") as f:
            for chunk in iter(lambda:f.read(8*1024*1024),b""):md5.update(chunk)
        if md5.hexdigest()!=item["checksum"].split(":")[-1]:raise ValueError("Archive MD5 mismatch")
        label=archive.name.split("-")[0]
        if cached and label=="collision":
            for row in (r for r in cached["records"] if r["archive"]==archive.name):
                name=row["name"];seen.add(name);records.append(row);shutil.copy2(cache/(name+".npz"),out/(name+".npz"))
            continue
        names=subprocess.check_output(["tar","-tf",str(archive)],text=True).splitlines()
        needed=[n for n in names if n.endswith(("JK_MsrExtTrq.mat","JK_moments.mat"))]
        for name in needed:
            parts=PurePosixPath(name)
            if parts.is_absolute() or ".." in parts.parts or "\\" in name or ":" in name:raise ValueError("Unsafe archive member")
        folder=root/"extracted"/archive.name.split(".")[0];folder.mkdir(exist_ok=True,parents=True)
        subprocess.run(["tar","-xf",str(archive),"-C",str(folder),*needed],check=True)
        for moments in sorted(folder.rglob("JK_moments.mat")):
            name=label+"-"+moments.parent.name
            if name in known or name in seen:raise ValueError(f"Overlapping source trial {name}")
            seen.add(name)
            x=np.asarray(loadmat(moments.parent/"JK_MsrExtTrq.mat")["MsrExtTrq"][1],dtype="<f4")
            labels=loadmat(moments)["JK_moments"].ravel().astype(int)-1
            assert np.isfinite(x).all() and np.all(np.diff(labels)>0)
            with TemporaryDirectory(dir=root) as temp:
                raw=Path(temp)/"signal.f32";x.tofile(raw)
                lines=subprocess.check_output([str(exe),str(raw),config],text=True).splitlines()
            times=np.array([int(line.split()[1]) for line in lines],dtype=int)
            f=np.array([[float(v) for v in line.split()[2:]] for line in lines],dtype=np.float32).reshape(-1,5)
            matches=np.array(match(times,labels),dtype=int)
            detected=np.array([x[t-256:t+768] for t in times],dtype=np.float32).reshape(-1,1024)
            valid=[e for e in labels if e>=256 and e+768<=len(x)]
            pre=[x[e-256:e+768] for e in valid]
            normal_starts=[s for s in range(0,len(x)-1023,1024) if np.all((labels<s-1024)|(labels>=s+2048))]
            rng=np.random.default_rng(2027)
            starts=rng.choice(normal_starts,min(len(valid),len(normal_starts)),replace=False)
            pre.extend(x[s:s+1024] for s in starts)
            pre_y=np.asarray([label]*len(valid)+["normal"]*len(starts))
            np.savez(out/(name+".npz"),candidate_times=times,candidate_matches=matches,candidate_features=f,
                     candidate_clips=detected,pre_clips=np.asarray(pre,dtype=np.float32),
                     pre_labels=pre_y,pre_features=np.asarray([features(v) for v in pre],dtype=np.float32),
                     annotations=labels,duration=len(x)/1000)
            records.append(dict(name=name,label=label,archive=archive.name,annotations=len(labels),candidates=len(times)))
            print(name,len(labels),len(times),flush=True)
    manifest=dict(frozen_hashes=hashes,threshold=threshold,span=span,multiplier=multiplier,records=records)
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print(f"Prepared {len(records)} independent trials")
if __name__=="__main__":main()


