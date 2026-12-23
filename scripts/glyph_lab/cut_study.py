"""Measure image-only hypotheses against MJ bands after inference, never during it."""
import argparse
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.special import expit, softmax

from band_dictionary import GROUP, MAX, MIN, splits
from comparison import read
from cut_data import SIDE, raster
from highres import images
from metrics import save_json
from prepare import ROOT,digest
from terminal_data import source

BINARY=ROOT/"target/release/examples/glyph_cut"
CENTERS=(np.arange(SIDE)+.5)*(200/SIDE)
PARTS=("validation","test","confirm","reserve512","gj")
TRAIN_WEIGHT=12.
RADIUS=7.5


def checkpoint(root,name,epoch):
    directory=root/GROUP/"cuts"/name
    w=directory/f"epoch-{epoch:03}.bpk"
    history=read(directory/"training.json")
    run=history[epoch-1]
    if epoch<1 or run["epoch"]!=epoch:
        raise ValueError("model is incomplete")
    data=Path(run["images"]).resolve().parent
    if data.parent!=(root/GROUP/"cuts").resolve():
        raise ValueError("incorrect training source")
    meta=read(data/"data.json")
    if (Path(run["labels"]).resolve()!=data/"cuts.raw" or run["population"]!=meta["n"]
        or meta["dictionary"]!=digest(root/GROUP/"dictionary.json")
        or digest(Path(run["images"]))!=meta["inputs"] or digest(data/"cuts.raw")!=meta["labels"]):
        raise ValueError("training data mismatch")
    return w,{"model":digest(w),"training":digest(data/"data.json"),"epoch":run,"binary":digest(BINARY)}


def predict(x,weight,device="wgpu"):
    if x.shape[1:]!=(2,SIDE,SIDE) or x.dtype!=np.uint8 or len(x)==0:
        raise ValueError("expected a pair of oriented images per query")
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp)
        x.tofile(d/"images")
        subprocess.run([BINARY,"--initial",weight,"--input",d/"images","--out",d/"scores",
                        "--batch","256","--device",device],check=True)
        logits=np.fromfile(d/"scores","<f4").reshape(len(x),2,SIDE,2,29)
    if not np.isfinite(logits).all():
        raise ValueError("bad separation output")
    prob=expit(logits[...,1]-logits[...,0]-math.log(TRAIN_WEIGHT))
    return prob,softmax(logits[...,2:],axis=-1)


def proposals(scores,limit=10):
    """Suppress near duplicates only on the same side and axis."""
    if scores.shape!=(2,SIDE,2):
        raise ValueError("incorrect score map")
    possible=[]
    for a in range(2):
        for flip in range(2):
            span=200.-CENTERS if flip else CENTERS
            for j in np.flatnonzero((span>=MIN)&(span<=2*MAX)):
                possible.append((float(scores[a,j,flip]),a,int(j),flip))
    result=[]
    seen=set()
    for s,a,j,b in sorted(possible,reverse=True):
        if (a,j,b) in seen:
            continue
        result.append((s,a,j,b))
        seen.update((a,k,b) for k in range(j-3,j+4))
        if len(result)>=limit:
            break
    return result


def retrieve(targets,ranked,count=None):
    used=set()
    flags=[]
    for s,a,j,b in ranked:
        span=200.-CENTERS[j] if b else CENTERS[j]
        available=[(abs(r["span"]-span),k) for k,r in enumerate(targets)
            if r["axis"]==a and r["flip"]==b and k not in used]
        hit=bool(available and min(available)[0]<=RADIUS)
        good=False
        if hit:
            k=min(available)[1]
            used.add(k)
            if count is not None:
                good=(int(np.argmax(count[a,j,b]))+2==len(targets[k]["idx"]))
        flags.append((s,int(hit),int(good)))
    return flags


def measures(truth,scores,counts=None):
    cases=[retrieve(values,proposals(s),None if counts is None else counts[i])
           for i,(values,s) in enumerate(zip(truth,scores,strict=True))]
    total=sum(map(len,truth))
    if not total:
        raise ValueError("empty control")
    f=np.array([v for rows in cases for v in rows])
    order=np.argsort(-f[:,0],kind="stable")
    result={"images":len(cases),"eligible":sum(bool(v) for v in truth),"truth":total}
    for limit in (1,3,6,10):
        data=[rows[:limit] for rows in cases]
        result[limit]={"matched":sum(v[1] for rows in data for v in rows),
             "detected":sum(any(x[1] for x in rows) for rows in data),
             "right_count":sum(v[2] for rows in data for v in rows)}
    hit=f[order,1]
    precision=np.cumsum(hit)/np.arange(1,len(hit)+1)
    result["ap"]=float(precision@hit/total)
    return result


def run(root,name,epoch,part,view="ref"):
    if part not in PARTS or view not in ("ref","src","dst"):
        raise ValueError("unknown partition or raster")
    weights,cfg=checkpoint(root,name,epoch)
    raw=images(root/part,view,128)
    x=raster(raw)
    cfg.update(image=digest(root/part/f"{view}128.raw"),order=digest(root/part/"manifest.json"))
    folder=weights.parent/f"epoch-{epoch:03}"
    folder.mkdir(exist_ok=True)
    dest=folder/f"{part}-{view}.npz"
    info=dest.with_suffix(".json")
    if info.exists():
        desc=read(info)
        if desc["config"]!=cfg or desc["outputs"]!=digest(dest):
            raise ValueError("mismatched decomposition")
        with np.load(dest,allow_pickle=False) as z:
            scores=z["score"]
            count=z["count"]
    else:
        scores,count=predict(x,weights)
        np.savez(dest,score=scores,count=count)
        save_json(info,dict(config=cfg,outputs=digest(dest)))
    if part=="gj":
        print("predicted",part,len(x),np.count_nonzero(scores.max((1,2,3))>=.5),flush=True)
        return
    # Only now read the evaluation KAGE strings.
    labels,lines,deps,_=source(root,part)
    if set(r["id"] for r in labels)&set(r["id"] for r in read(root/"train.json")):
        raise ValueError("training leakage")
    truth=[list(splits(p,deps)) for p in lines]
    space=1.-x.mean(3)/255.
    baseline=np.repeat(space[:,:,:,None],2,3)
    report={"output":digest(info),"radius":RADIUS,"projection":measures(truth,baseline),
            "learned":measures(truth,scores,count)}
    save_json(folder/f"metrics-{part}-{view}.json",report)
    for key in ("projection","learned"):
        s=report[key]
        print(name,epoch,part,view,key,s["truth"],s["eligible"],
            [s[k]["matched"] for k in (1,3,6,10)],s[1]["right_count"],round(s["ap"],4),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("name")
    p.add_argument("epoch",type=int)
    p.add_argument("part",choices=PARTS)
    p.add_argument("--view",choices=("ref","src","dst"),default="ref")
    a=p.parse_args()
    run(a.root,a.name,a.epoch,a.part,a.view)
