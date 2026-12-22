"""Calculated recorder+arena capacity tradeoff, using the frozen five-fold host scores.
Budget is only memory available to records and reserved arena. Common queues/stacks are excluded.
Actual total ESP32 heap/stack measurements are a separate target experiment.
"""
from pathlib import Path
import csv,json
import numpy as np
RECORD_BYTES=4108 # sizeof Record on 64-bit Windows / ESP32-S3 expected; verify on target.
ARENA={"latest":0,"peak":0,"features":16*1024,"cnn":40*1024}
def main():
    output=[]
    for budget in (16,24,32,48,64,96):
        for policy,arena in ARENA.items():
            slots=max(0,(budget*1024-arena)//RECORD_BYTES)
            held=total=0
            for fold in range(5):
                d=np.load(f"results/trial_validation/raw_fold_{fold}.npz")
                cnn=np.load(f"results/cnn/fold_{fold}_scores.npz")
                order=d["order"];truth=cnn["truth"]==int(d["collision_index"]);total+=int(truth.sum())
                if policy=="latest":score=None
                elif policy=="peak":score=np.max(np.abs(np.diff(d["raw_test"],axis=1)),axis=1)
                elif policy=="features":score=cnn["feature_int8"][:,int(d["collision_index"])]
                else:score=cnn["int8"][:,int(d["collision_index"])]
                for start in range(0,len(order),20):
                    batch=list(map(int,order[start:start+20]))
                    selected=(list(reversed(batch)) if score is None else sorted(batch,key=lambda i:-float(score[i])))[:slots]
                    held+=int(truth[selected].sum())
            output.append(dict(budget_kib=budget,policy=policy,arena_bytes=arena,slots=slots,collisions_saved=held,total_collisions=total,retention=held/total))
    path=Path("results/cnn/equal_ram_budget.csv")
    with path.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=output[0]);w.writeheader();w.writerows(output)
    for r in output:print(f'{r["budget_kib"]:3} KiB {r["policy"]:8} {r["slots"]:2} slots {r["collisions_saved"]:3}/{r["total_collisions"]}')
if __name__=="__main__":main()
