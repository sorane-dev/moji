"""Matched control with linear displacement instead of the convolutional predictor.

Use every valid training pair, all patches, directions and positions. Input
resolution, contour reconstruction, geometric correction and CFF2 are shared.
"""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.linalg import solve
from comparison import read
from metrics import save_json
from motion_data import FOLDER,WIDTH,WEIGHTS
from prepare import digest

BATCH=8192
RIDGE=.0001


def matrix(x):
    y=x.astype(np.float32)*(1/127.5)-1.
    return np.column_stack((y,np.ones(len(y),dtype=np.float32)))


def fit(root):
    folder=root/FOLDER/"fit-16384"
    info=read(folder/"manifest.json")
    data=folder/"inputs.raw"
    labels=folder/"labels.raw"
    if digest(data)!=info["data"] or digest(labels)!=info["labels"] or list(WEIGHTS)!=info["weights"]:
        raise ValueError("different data for control")
    tiles=np.memmap(data,mode="r",dtype=np.uint8).reshape(-1,WIDTH)
    targets=np.memmap(labels,mode="r",dtype=np.uint8).reshape(-1,3,2)
    if len(tiles)!=len(targets):
        raise ValueError("wrong feature count")
    start=monotonic()
    coef=[]
    for i,w in enumerate(WEIGHTS):
        lhs=np.zeros((WIDTH+1,WIDTH+1))
        rhs=np.zeros((WIDTH+1,2))
        samples=0
        for j in range(0,len(tiles),BATCH):
            y=targets[j:j+BATCH,i]
            keep=y[:,0]!=0
            t=y[keep].astype(np.float32)-128.
            x=matrix(tiles[j:j+BATCH][keep])
            lhs+=x.T@x
            rhs+=x.T@t
            samples+=len(t)
        lhs+=np.diag(np.r_[np.full(WIDTH,samples*RIDGE),0.])
        coef.append(solve(lhs,rhs,assume_a="pos"))
        print(w,samples,round(monotonic()-start,1),flush=True)
    path=root/FOLDER/"control.npy"
    np.save(path,np.column_stack(coef))
    save_json(path.with_suffix(".json"),dict(source=digest(folder/"manifest.json"),penalty=RIDGE,
                                            model=digest(path)))


def predict(root,inputs):
    file=root/FOLDER/"control.npy"
    if read(file.with_suffix(".json"))!=dict(source=digest(root/FOLDER/"fit-16384/manifest.json"),
        penalty=RIDGE,model=digest(file)):
        raise ValueError("unknown control")
    weights=np.load(file,allow_pickle=False)
    result=np.vstack([matrix(inputs[j:j+BATCH])@weights for j in range(0,len(inputs),BATCH)])
    return result.reshape(-1,3,2)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    fit(p.parse_args().root)
