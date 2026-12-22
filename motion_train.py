"""Train a source-specific INT8 motion classifier from separately recorded sessions.
Folders: data/motion/{normal,tap,vibration}/*.csv, each from a separate capture session.
No synthetic training output is deployed automatically.
"""
import argparse,csv,json
from pathlib import Path
import numpy as np
import tensorflow as tf
from cnn_experiment import header_bytes,infer
LABELS=("normal","tap","vibration")

def features(signal):
    values=np.asarray(signal,dtype=np.float32)
    d=values.astype(np.float64)
    return np.array([d.mean(),d.std(),np.sqrt(np.mean(d*d)),np.ptp(values),np.max(np.abs(np.diff(values)))],dtype=np.float32)
def windows(path,label):
    data=np.loadtxt(path,delimiter=",",skiprows=1,ndmin=2)
    if data.shape[1]!=5 or not np.isfinite(data).all():raise ValueError(f"Bad capture: {path}")
    indices=data[:,0]
    segments=np.split(data,np.flatnonzero(np.diff(indices)!=1)+1)
    result=[]
    for segment in segments:
        # Recompute magnitude from XYZ to use the same physical values as firmware.
        x=np.sqrt(np.sum(segment[:,1:4]**2,axis=1)).astype(np.float32)
        if label=="normal":
            result.extend(features(x[i:i+1024]) for i in range(0,len(x)-1023,1024))
        else:
            # Same causal trigger as the first sensor firmware, kept fixed in this experiment.
            background=0.;ready=256;trigger=None
            for i,value in enumerate(x):
                diff=abs(value-x[i-8]) if i>=8 else 0.
                if i>=ready and trigger is None and diff>=max(.25,5*background):
                    trigger=i;ready=i+1000
                if trigger is None and i>=8:background+=.002*(diff-background)
                if trigger is not None and i==trigger+767:
                    result.append(features(x[trigger-256:trigger+768]));trigger=None
    return np.array(result,dtype=np.float32).reshape(-1,5)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--data",default="data/motion");p.add_argument("--out",default="results/motion");p.add_argument("--deploy",action="store_true");a=p.parse_args()
    root=Path(a.data);out=Path(a.out);out.mkdir(exist_ok=True,parents=True)
    train_x=[];train_y=[];test_x=[];test_y=[];groups=[]
    rng=np.random.default_rng(2027)
    for target,label in enumerate(LABELS):
        files=sorted((root/label).glob("*.csv"))
        if len(files)<5:raise ValueError(f"Collect at least five independent {label} sessions")
        order=rng.permutation(len(files))
        heldout=set(order[:max(1,len(files)//5)])
        for index,path in enumerate(files):
            f=windows(path,label)
            if len(f)==0:raise ValueError(f"No complete {label} windows in {path}; collect a longer session or label again")
            sets=(test_x,test_y) if index in heldout else (train_x,train_y)
            sets[0].extend(f);sets[1].extend([target]*len(f))
            groups.append(dict(file=str(path),label=label,test=index in heldout,windows=len(f)))
    x=np.asarray(train_x,np.float32);y=np.asarray(train_y);z=np.asarray(test_x,np.float32);truth=np.asarray(test_y)
    mean=x.mean(axis=0,dtype=np.float64);scale=x.std(axis=0,dtype=np.float64);scale=np.where(scale>1e-8,scale,1.)
    x=((x-mean).astype(np.float32)/scale).astype(np.float32)
    z=((z-mean).astype(np.float32)/scale).astype(np.float32)
    tf.keras.utils.set_random_seed(2027)
    model=tf.keras.Sequential([tf.keras.layers.Input((5,)),tf.keras.layers.Dense(16,activation="relu"),tf.keras.layers.Dense(8,activation="relu"),tf.keras.layers.Dense(3,activation="softmax")])
    model.compile(optimizer="adam",loss="sparse_categorical_crossentropy")
    model.fit(x,y,epochs=60,batch_size=16,verbose=0)
    c=tf.lite.TFLiteConverter.from_keras_model(model);c.optimizations=[tf.lite.Optimize.DEFAULT]
    order=rng.permutation(len(x))[:min(len(x),250)]
    c.representative_dataset=lambda:([x[i:i+1]] for i in order)
    c.target_spec.supported_ops=[tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    c.inference_input_type=c.inference_output_type=tf.int8
    blob=c.convert();path=out/"motion_int8.tflite";path.write_bytes(blob)
    prediction,_,inp,_,ops=infer(path,z);pred=prediction.argmax(axis=1)
    matrix=np.zeros((3,3),dtype=int)
    for actual,chosen in zip(truth,pred):matrix[actual,chosen]+=1
    summary=dict(classes=LABELS,sessions=groups,confusion=matrix.tolist(),test_accuracy=float((truth==pred).mean()),operators=ops,model_bytes=len(blob))
    (out/"metrics.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
    if a.deploy:
        s,zero=inp["quantization"]
        Path("firmware_assets/motion_model.h").write_text(header_bytes("motion_data",blob))
        Path("firmware_assets/motion_config.h").write_text("#pragma once\ninline constexpr double motion_mean[5]={"+",".join(map(str,mean))+"};\ninline constexpr double motion_scale[5]={"+",".join(map(str,scale))+"};\n"+f"inline constexpr float motion_input_scale={s:.12g}f;\ninline constexpr int motion_input_zero={zero};\ninline constexpr int motion_target_output=1;\n")
if __name__=="__main__":main()
