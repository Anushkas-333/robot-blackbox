"""Evaluate frozen five-feature and waveform models on entirely new source trials."""
from pathlib import Path
import argparse,csv,json,hashlib
import numpy as np
import tensorflow as tf
from cnn_experiment import preprocess
def runtime(path):
    i=tf.lite.Interpreter(model_path=str(path),num_threads=1);i.allocate_tensors()
    inp,out=i.get_input_details()[0],i.get_output_details()[0]
    def run(x):
        s,z=inp["quantization"]
        values=np.clip(np.rint(x/s+z),-128,127).astype(np.int8) if inp["dtype"]==np.int8 else x.astype(np.float32)
        result=[]
        for item in values:
            i.set_tensor(inp["index"],item[None,...]);i.invoke();result.append(i.get_tensor(out["index"])[0].copy())
        return np.array(result).reshape(-1,3)
    return run
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--prepared",default=r"D:\robot-blackbox-tools\unseen\prepared");a=p.parse_args()
    root=Path(a.prepared);out=Path("results/unseen");out.mkdir(exist_ok=True,parents=True)
    manifest=json.loads((root/"manifest.json").read_text())
    for f,h in manifest["frozen_hashes"].items():
        if hashlib.sha256(Path(f).read_bytes()).hexdigest()!=h:raise ValueError(f"Frozen model changed: {f}")
    d=np.load("results/trial_validation/raw_fold_0.npz");mean,scale,classes=d["mean"],d["scale"],d["classes"]
    collision=int(d["collision_index"])
    import re
    cfg=Path("firmware_assets/cnn_config.h").read_text()
    cnn_mean=float(re.search(r"cnn_mean=([^;]+)",cfg)[1]);cnn_scale=float(re.search(r"cnn_scale=([^;]+)",cfg)[1])
    feature=runtime("results/trial_validation/fold_0_int8.tflite")
    feature_fp=runtime("results/trial_validation/fold_0_fp32.tflite")
    cnn=runtime("results/cnn/fold_0_int8.tflite")
    cnn_fp=runtime("results/cnn/fold_0_fp32.tflite")
    rows=[];trials={}
    for m in manifest["records"]:
        name,label=m["name"],m["label"]
        with np.load(root/(name+".npz")) as z:
            timestamps,matched,annotations=z["candidate_times"],z["candidate_matches"],z["annotations"]
            candidates=z["candidate_features"];waves=z["candidate_clips"];duration=float(z["duration"])
            labels=z["pre_labels"];pre_f=z["pre_features"];pre_clip=z["pre_clips"]
        def encode(f):return ((f-mean).astype(np.float32)/scale).astype(np.float32)
        def cnn_data(c):return ((preprocess(c)-cnn_mean)/cnn_scale).astype(np.float32)[:,:,None,None]
        pre=f=feature(encode(pre_f));pre_fp=feature_fp(encode(pre_f))
        pre_cnn=cnn(cnn_data(pre_clip));pre_cnn_fp=cnn_fp(cnn_data(pre_clip))
        result=feature(encode(candidates));cnn_result=cnn(cnn_data(waves))
        labels_num=np.array([list(classes).index(v) for v in labels])
        hits=int((matched>=0).sum());is_collision=(matched>=0)&(label=="collision")
        events=[(int(t),float(peak),int(f),int(c),bool(b),name) for t,peak,f,c,b in zip(timestamps,candidates[:,4],result[:,collision],cnn_result[:,collision],is_collision)]
        trials[name]=events
        rows.append(dict(trial=name,label=label,duration=duration,annotations=len(annotations),matched=hits,
                         false=len(timestamps)-hits,collisions=len(annotations) if label=="collision" else 0,
                         collision_found=int(is_collision.sum()),pre_count=len(labels),
                         feature_correct=int((pre.argmax(1)==labels_num).sum()),cnn_correct=int((pre_cnn.argmax(1)==labels_num).sum()),
                         feature_fp_correct=int((pre_fp.argmax(1)==labels_num).sum()),cnn_fp_correct=int((pre_cnn_fp.argmax(1)==labels_num).sum()),
                         feature_changed=int((pre.argmax(1)!=pre_fp.argmax(1)).sum()),cnn_changed=int((pre_cnn.argmax(1)!=pre_cnn_fp.argmax(1)).sum())))
    with (out/"trial_metrics.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    names=[r["trial"] for r in rows]
    columns=[k for k in rows[0] if k not in ("trial","label")]
    totals={k:sum(r[k] for r in rows) for k in columns}
    totals["trials"]=len(rows);totals["collision_recall"]=totals["collision_found"]/totals["collisions"]
    totals["false_per_hour"]=totals["false"]*3600/totals["duration"]
    totals["feature_accuracy"]=totals["feature_correct"]/totals["pre_count"];totals["cnn_accuracy"]=totals["cnn_correct"]/totals["pre_count"]
    # Trial-resampled collision recall confidence interval, not window-level bootstrap.
    coll=[r for r in rows if r["label"]=="collision"]
    rng=np.random.default_rng(2027);boot=[]
    for _ in range(2000):
        res=[coll[i] for i in rng.integers(0,len(coll),size=len(coll))]
        boot.append(sum(r["collision_found"] for r in res)/sum(r["collisions"] for r in res))
    totals["collision_recall_95pct_trial_bootstrap"]=np.percentile(boot,[2.5,97.5]).tolist()
    policies=("fifo","latest","peak","features","cnn","oracle")
    retained=dict.fromkeys(policies,0);uplink=dict.fromkeys(policies,0)
    from itertools import zip_longest
    collisions=sorted(k for k in names if k.startswith("collision"));contacts=sorted(k for k in names if k.startswith("contact"))
    def order(chunk,policy):
        return sorted(range(len(chunk)),key=lambda i:(i,) if policy=="fifo" else (-i,) if policy=="latest" else (-float(chunk[i][{"peak":1,"features":2,"cnn":3,"oracle":4}[policy]]),i))
    for a,b in zip_longest(collisions,contacts):
        events=sorted(trials.get(a,[])+trials.get(b,[]),key=lambda e:(e[0],e[5]))
        for start in range(0,len(events),20):
            chunk=events[start:start+20]
            for policy in policies:retained[policy]+=sum(chunk[i][4] for i in order(chunk,policy)[:4])
        for policy in policies:uplink[policy]+=sum(events[i][4] for i in order(events,policy)[:5])
    totals["constructed_mixed_four_slot_retention"]=retained
    totals["constructed_mixed_20KiB_uplink"]=uplink
    totals["pairs"]=max(len(collisions),len(contacts))
    (out/"summary.json").write_text(json.dumps(totals,indent=2))
    (out/"frozen_manifest.json").write_text(json.dumps(manifest,indent=2))
    print(json.dumps(totals,indent=2))
if __name__=="__main__":main()
