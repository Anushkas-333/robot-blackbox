"""Regression using the frozen 116-clip derived-feature fixture. No raw KUKA archive needed."""
import argparse,json
from pathlib import Path
import numpy as np
import tensorflow as tf
FIXTURE=Path("fixtures/model_reference.json")
def interpreter(path):
    model=tf.lite.Interpreter(model_path=str(path),num_threads=1);model.allocate_tensors()
    return model
def infer(model,values):
    inp,out=model.get_input_details()[0],model.get_output_details()[0]
    answer=[]
    for row in values:
        model.set_tensor(inp["index"],row[None,:].astype(inp["dtype"]));model.invoke()
        answer.append(model.get_tensor(out["index"])[0].copy())
    return np.array(answer)
def select(rows,scores):
    saved=[]
    for start in range(0,len(rows),20):
        group=rows[start:start+20]
        saved+=sorted(group,key=lambda r:-float(scores[r["id"]]))[:4]
    return [r["id"] for r in saved]
def create():
    data=np.load("results/trial_validation/raw_fold_0.npz")
    fixture=Path("results/trial_validation/board_fixture")
    x=np.asarray(data["x_test"],dtype=np.float32)
    q=np.fromfile(fixture/"reference_inputs.i8",dtype=np.int8).reshape(-1,5)
    fp_path=Path("firmware_assets/reference_model_fp32.tflite")
    fp_path.write_bytes(Path("results/trial_validation/fold_0_fp32.tflite").read_bytes())
    fp=infer(interpreter(fp_path),x)
    result=infer(interpreter("firmware_assets/model_int8.tflite"),q)
    rows=[dict(batch=int(b),id=int(i),collision=bool(y)) for b,i,score,y in np.loadtxt(fixture/"replay.txt",dtype=int)]
    data=dict(attribution="Zhang et al. KUKA robot data, https://zenodo.org/records/6461868. Derived standardized features only; no raw torque waveform.",
              standardized=x.tolist(),quantized=q.tolist(),fp32=fp.tolist(),int8=result.tolist(),
              order=rows,selected_fp32=select(rows,fp[:,0]),selected_int8=select(rows,result[:,0]))
    FIXTURE.parent.mkdir(exist_ok=True,parents=True)
    if FIXTURE.exists():raise FileExistsError("Reference already created; preserve it or deliberately version a new fixture.")
    FIXTURE.write_text(json.dumps(data,separators=(",",":")))
def verify():
    data=json.loads(FIXTURE.read_text());x=np.array(data["standardized"],dtype=np.float32);q=np.array(data["quantized"],dtype=np.int8)
    fp=infer(interpreter("firmware_assets/reference_model_fp32.tflite"),x)
    model=interpreter("firmware_assets/model_int8.tflite");inp=model.get_input_details()[0];s,z=inp["quantization"]
    np.testing.assert_array_equal(np.clip(np.rint(x/s+z),-128,127).astype(np.int8),q)
    result=infer(model,q)
    np.testing.assert_allclose(fp,data["fp32"],atol=1e-5,rtol=1e-5)
    score_delta=np.max(np.abs(result.astype(int)-np.array(data["int8"])))
    if score_delta>1:raise AssertionError(f"INT8 runtime difference {score_delta}")
    ref=set(data["selected_int8"]);chosen=set(select(data["order"],result[:,0]))
    truth={r["id"] for r in data["order"] if r["collision"]}
    fp_kept=set(select(data["order"],fp[:,0]))
    print(json.dumps(dict(clips=len(x),quantized_input_values=x.size,max_score_delta=int(score_delta),
                          fp32_collision_records=len(fp_kept&truth),int8_collision_records=len(chosen&truth),
                          lost_by_quantization=len((fp_kept-chosen)&truth),recovered_by_quantization=len((chosen-fp_kept)&truth),
                          retained_id_changes=len(ref.symmetric_difference(chosen))),indent=2))
    if chosen!=ref:raise AssertionError("Retained records differ from the frozen reference.")
    print("Model and selection regression passed.")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--create",action="store_true");a=p.parse_args()
    if a.create:create()
    verify()
