"""Paired feature model and waveform CNN on the original five trial splits."""
import os
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL","2")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS","0")
from pathlib import Path
import numpy as np
import tensorflow as tf
import json,csv
OUT=Path("results/cnn")
FOLDS=Path("results/trial_validation")
def preprocess(raw):
    # Four-sample finite impulse response boxcar, followed by decimation.
    # Sum in float64 to mirror the C++ preprocessing precisely.
    return raw.reshape(-1,256,4).mean(axis=2,dtype=np.float64).astype(np.float32)
def infer(path,x):
    i=tf.lite.Interpreter(model_path=str(path),num_threads=1)
    i.allocate_tensors()
    inp,out=i.get_input_details()[0],i.get_output_details()[0]
    scale,zero=inp["quantization"]
    inputs=np.clip(np.rint(x/scale+zero),-128,127).astype(np.int8) if inp["dtype"]==np.int8 else x
    result=[]
    for v in inputs:
        i.set_tensor(inp["index"],v[None,...]);i.invoke()
        result.append(i.get_tensor(out["index"])[0].copy())
    return np.asarray(result),inputs,inp,out,[d["op_name"] for d in i._get_ops_details() if d["op_name"]!="DELEGATE"]
def header_bytes(name,raw):
    vals=",\n    ".join(", ".join(f"0x{b:02x}" for b in raw[i:i+16]) for i in range(0,len(raw),16))
    return f"#pragma once\n#include <cstdint>\n#include <cstddef>\nalignas(16) inline constexpr uint8_t {name}[]={{\n    {vals}\n}};\ninline constexpr size_t {name}_size=sizeof({name});\n"
def main():
    OUT.mkdir(exist_ok=True,parents=True)
    data=np.load("results/raw_trial_dataset.npz")
    # Existing fold file already contains the held-out clips and labels.
    raw,labels,groups=data["signals"],data["labels"],data["groups"]
    summary=[]
    for fold in range(5):
        tf.keras.backend.clear_session()
        tf.keras.utils.set_random_seed(2027+fold)
        with np.load(FOLDS/f"raw_fold_{fold}.npz") as d:
            test_raw=d["raw_test"]; test_groups=d["test_groups"]; test_y=d["y_test"]
            classes=d["classes"]; collision=int(d["collision_index"]); order=d["order"]
            x_test=d["x_test"]
        train=~np.isin(groups,np.unique(test_groups))
        classes=np.asarray(classes).astype(str)
        # Fold labels may have been encoded already.
        test_y=np.array([list(classes).index(v) for v in test_y.astype(str)]) if test_y.dtype.kind in "US" else test_y.astype(int)
        train_y=np.array([list(classes).index(v) for v in labels[train].astype(str)])
        train_raw=preprocess(raw[train]);test=preprocess(test_raw)
        mean=float(train_raw.mean(dtype=np.float64));scale=float(train_raw.std(dtype=np.float64))
        x=((train_raw-mean)/scale).astype(np.float32)[:,:,None,None]
        z=((test-mean)/scale).astype(np.float32)[:,:,None,None]
        L=tf.keras.layers
        model=tf.keras.Sequential([L.Input((256,1,1)),L.Conv2D(8,(7,1),strides=(2,1),activation="relu"),
                L.Conv2D(16,(5,1),strides=(2,1),activation="relu"),L.GlobalAveragePooling2D(),
                L.Dense(len(classes),activation="softmax")])
        model.compile(optimizer=tf.keras.optimizers.Adam(0.001),loss="sparse_categorical_crossentropy",metrics=["accuracy"])
        model.fit(x,train_y,batch_size=32,epochs=35,shuffle=True,verbose=0)
        saver=OUT/f"fold_{fold}"
        convert=tf.lite.TFLiteConverter.from_keras_model(model)
        fp=convert.convert();fp_path=saver.with_name(saver.name+"_fp32.tflite");fp_path.write_bytes(fp)
        convert=tf.lite.TFLiteConverter.from_keras_model(model)
        convert.optimizations=[tf.lite.Optimize.DEFAULT]
        rng=np.random.default_rng(fold)
        calibration=rng.permutation(len(x))[:min(250,len(x))]
        convert.representative_dataset=lambda: ([x[i:i+1]] for i in calibration)
        convert.target_spec.supported_ops=[tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
        convert.inference_input_type=convert.inference_output_type=tf.int8
        raw_int=convert.convert();int_path=saver.with_name(saver.name+"_int8.tflite");int_path.write_bytes(raw_int)
        p,_,_,_,_=infer(fp_path,z)
        q,inputs,inp,out,ops=infer(int_path,z)
        feature_int,_,_,_,_=infer(FOLDS/f"fold_{fold}_int8.tflite",x_test.astype(np.float32))
        methods={"latest":np.arange(len(order)), "peak":np.max(np.abs(np.diff(test_raw[order],axis=1)),axis=1),
                 "feature_int8":feature_int[order,collision],"cnn_fp32":p[order,collision],"cnn_int8":q[order,collision]}
        truth=test_y[order]==collision
        for method,scores in methods.items():
            kept=0
            for start in range(0,len(order),20):
                slots=sorted(range(start,min(start+20,len(order))),key=lambda i:(-float(scores[i]),i))[:4]
                kept+=int(truth[slots].sum())
            summary.append(dict(fold=fold+1,model=method,collisions=int(truth.sum()),retained=kept,
                    accuracy=float((np.argmax(q if method=="cnn_int8" else p if method=="cnn_fp32" else feature_int,axis=1)==test_y).mean()) if method in ("cnn_int8","cnn_fp32","feature_int8") else "",
                    model_bytes=len(raw_int) if method=="cnn_int8" else len(fp) if method=="cnn_fp32" else (FOLDS/f"fold_{fold}_int8.tflite").stat().st_size if method=="feature_int8" else 0))
        np.savez(OUT/f"fold_{fold}_scores.npz",inputs=inputs,fp32=p,int8=q,feature_int8=feature_int,truth=test_y)
        if fold==0:
            Path("firmware_assets/cnn_model.h").write_text(header_bytes("cnn_data",raw_int))
            s,zero=inp["quantization"]
            Path("firmware_assets/cnn_config.h").write_text(f"#pragma once\ninline constexpr double cnn_mean={mean:.17g};\ninline constexpr double cnn_scale={scale:.17g};\ninline constexpr float cnn_input_scale={s:.12g}f;\ninline constexpr int cnn_input_zero={zero};\ninline constexpr int cnn_collision_output={collision};\n")
            (OUT/"fold_0_operators.json").write_text(json.dumps(ops))
            inputs.tofile(OUT/"reference_cnn_inputs.i8")
            np.asarray(test_raw,dtype="<f4").tofile(OUT/"reference_cnn_clips.f32")
        print("Fold",fold+1,"accuracy",float((q.argmax(1)==test_y).mean()),"ops",ops,flush=True)
    with (OUT/"comparison.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=summary[0]);w.writeheader();w.writerows(summary)
    print(json.dumps({m:{k:sum(r[k] for r in summary if r["model"]==m) for k in ("collisions","retained")} for m in methods},indent=2))
if __name__=="__main__":main()
