"""Pilot adaptive trigger metrics, mixed incident retention and uplink comparisons."""
from pathlib import Path
import csv, json
import numpy as np
import tensorflow as tf
from collections import defaultdict
ROOT=Path("results/stream_adaptive")
MODELS=Path("results/trial_validation")

def infer(fold,features):
    i=tf.lite.Interpreter(model_path=str(MODELS/f"fold_{fold}_int8.tflite"),num_threads=1)
    i.allocate_tensors()
    inp,out=i.get_input_details()[0],i.get_output_details()[0]
    with np.load(MODELS/f"raw_fold_{fold}.npz") as f:
        scaled=((features-f["mean"]).astype(np.float32)/f["scale"]).astype(np.float32)
        collision=int(f["collision_index"])
    s,z=inp["quantization"]
    inputs=np.clip(np.rint(scaled/s+z),-128,127).astype(np.int8)
    scores=[]
    for x in inputs:
        i.set_tensor(inp["index"],x[None,:]);i.invoke()
        scores.append(int(i.get_tensor(out["index"])[0,collision]))
    return scores

def main():
    rows=[]; pairs=defaultdict(list)
    manifest=json.loads((ROOT/"manifest.json").read_text())
    for m in manifest:
        name,fold=m["name"],m["fold"]
        with np.load(ROOT/(name+".npz")) as d:
            times,matches,annotations,features=[d[k] for k in ("times","matches","annotations","features")]
            duration=len(d["raw"])/1000
        scores=infer(fold,features)
        actual=(matches>=0)&name.startswith("collision")
        for t,peak,score,true in zip(times,features[:,4],scores,actual):
            pairs[fold].append((int(t),float(peak),score,bool(true),name))
        rows.append(dict(trial=name,fold=fold,annotations=len(annotations),duration_seconds=duration,
                         candidates=len(times),matched=int((matches>=0).sum()),false=int((matches<0).sum()),
                         collisions=len(annotations) if name.startswith("collision") else 0,
                         collisions_found=int(actual.sum())))
    with (ROOT/"trigger_metrics.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    result={k:sum(r[k] for r in rows) for k in ("annotations","duration_seconds","candidates","matched","false","collisions","collisions_found")}
    result.update(recall=result["matched"]/result["annotations"],precision=result["matched"]/result["candidates"],
                  collision_recall=result["collisions_found"]/result["collisions"],
                  false_per_hour=result["false"]*3600/result["duration_seconds"])
    (ROOT/"trigger_metrics.json").write_text(json.dumps(result,indent=2))
    # Construct a backlog by interleaving each held-out collision and contact trial
    # by relative timestamp. This is an explicitly constructed mixed workload.
    # Model and trigger are fitted on other trials. Arrival ties are deterministic.
    policies=("fifo","latest","peak","int8","oracle")
    budgets=[1,2,4,5,8,12,20]
    retention={p:[0]*len(budgets) for p in policies}
    uplink={p:[0]*len(budgets) for p in policies}
    for fold,events in pairs.items():
        events=sorted(events,key=lambda e:(e[0],e[4]))
        def order(chunk,p):
            return sorted(range(len(chunk)),key=lambda i:
                (i,) if p=="fifo" else (-i,) if p=="latest" else
                (-float(chunk[i][{"peak":1,"int8":2,"oracle":3}[p]]),i))
        # Four-record retention across batches of 20 arrivals (vary capacity).
        for chunk_start in range(0,len(events),20):
            chunk=events[chunk_start:chunk_start+20]
            for p in policies:
                ranked=order(chunk,p)
                for b,k in enumerate(budgets):
                    retention[p][b]+=sum(chunk[i][3] for i in ranked[:k])
        # One full backlog per fold. Each identical float32 payload = 4096 bytes.
        for p in policies:
            ranked=order(events,p)
            for b,k in enumerate(budgets):
                uplink[p][b]+=sum(events[i][3] for i in ranked[:k])
    summary={"trigger":result,"constructed_backlog":True,"slots":budgets,
             "collision_retention_counts":retention,"collision_uplink_counts":uplink,
             "uplink_bytes_per_fold":[4096*k for k in budgets]}
    (ROOT/"benchmark.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))

if __name__=="__main__":main()


