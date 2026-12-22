"""End-to-end evaluation: causal trigger + actual INT8 classification + bounded recording."""
import csv
import json
from pathlib import Path
import numpy as np
import tensorflow as tf

ROOT=Path("results/stream")
MODELS=Path("results/trial_validation")

def main():
    manifest=json.loads((ROOT/"manifest.json").read_text())
    rows=[]
    for meta in manifest:
        name,fold=meta["name"],meta["fold"]
        with np.load(ROOT/(name+".npz")) as d:
            times, matches, annotations, features = [d[k] for k in ("times","matches","annotations","features")]
            duration=len(d["raw"])/1000
        model=tf.lite.Interpreter(model_path=str(MODELS/f"fold_{fold}_int8.tflite"),num_threads=1)
        model.allocate_tensors()
        inp,out=model.get_input_details()[0],model.get_output_details()[0]
        with np.load(MODELS/f"raw_fold_{fold}.npz") as f:
            scaled=((features-f["mean"]).astype(np.float32)/f["scale"]).astype(np.float32)
            collision=int(f["collision_index"])
        s,z=inp["quantization"]
        inputs=np.clip(np.rint(scaled/s+z),-128,127).astype(np.int8)
        scores=[]
        for x in inputs:
            model.set_tensor(inp["index"],x[None,:])
            model.invoke()
            scores.append(int(model.get_tensor(out["index"])[0,collision]))
        # Simulate a 60 second period without uploading. Each method gets four records.
        # Commit time, rather than centered annotation time, determines a window's batch.
        groups=(times+767)//60000
        is_collision=(matches>=0)&name.startswith("collision")
        methods={"latest":times, "peak":features[:,4], "int8":scores, "oracle":is_collision.astype(int)}
        kept={}
        for method,values in methods.items():
            count=0
            for group in np.unique(groups):
                indices=np.flatnonzero(groups==group)
                chosen=sorted(indices,key=lambda i:(-float(values[i]),i))[:4]
                count+=int(is_collision[chosen].sum())
            kept[method]=count
        row=dict(trial=name,threshold_nm=meta["threshold"],duration_seconds=duration,
                 annotations=len(annotations),candidates=len(times),
                 matched=int((matches>=0).sum()),false_triggers=int((matches<0).sum()),
                 collision_annotations=len(annotations) if name.startswith("collision") else 0,
                 median_trigger_offset_ms=float(np.median((times-matches)[matches>=0])) if (matches>=0).any() else None,
                 **kept)
        rows.append(row)
        np.savez(ROOT/(name+"_scores.npz"),scores=np.asarray(scores,dtype=np.int8),inputs=inputs)
    with (ROOT/"metrics.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader();writer.writerows(rows)
    keys=("annotations","candidates","matched","false_triggers","duration_seconds","collision_annotations","latest","peak","int8","oracle")
    summary={k:sum(row[k] for row in rows) for k in keys}
    summary["recall"]=summary["matched"]/summary["annotations"]
    summary["precision"]=summary["matched"]/summary["candidates"]
    summary["false_triggers_per_hour"]=summary["false_triggers"]*3600/summary["duration_seconds"]
    summary["collision_recall"] = sum(row["matched"] for row in rows if row["trial"].startswith("collision"))/summary["collision_annotations"]
    (ROOT/"metrics.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))

if __name__=="__main__":main()
