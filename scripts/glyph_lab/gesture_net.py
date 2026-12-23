"""Stroke-family recovery with a guide, using a split by whole programmes.

Positive examples have a known dot or curve that was replaced by its chord.
Study and query rows never enter fitting, including secondary strokes in a
held-back glyph. Never label suspicious GJ strokes as good or as defective.
"""
import argparse
import subprocess
from pathlib import Path

import numpy as np
from comparison import read
from gesture_data import GROUP, PARTS, TAGS, read_data
from metrics import save_json
from omission_data import FOLDS,indices
from prepare import ROOT, digest
from scipy.special import logsumexp

SEED=112741
EVAL=PARTS[1:]
PRETRAIN=11
ADAPT=8
BATCH=128


def family(meta):
    return (np.linalg.norm(meta[:,5:7]-meta[:,3:5],axis=1)>=25).astype(int)


def split(meta,valid,fold):
    if not 0<=fold<FOLDS:
        raise ValueError("bad query fold")
    groups=meta[:,2].astype(int)
    if not np.isin(groups,np.arange(FOLDS)).all():
        raise ValueError("invalid cross-fitting groups")
    trusted=(meta[:,-1]==0)&valid
    study=(groups==(fold+1)%FOLDS)
    query=(groups==fold)
    fit=trusted&~query&~study
    return fit,trusted&study,query


def write_labels(path,meta,fit,mode):
    if mode=="binary":
        target=np.column_stack([family(meta),meta[:,7]>0])
        fmt="%d"
    elif mode=="shape":
        target=meta[:,7:10]
        fmt=["%d","%d","%.9g","%.9g"]
    else:
        raise ValueError("unknown target")
    ids=np.flatnonzero(fit)
    if len(ids)==0:
        raise ValueError("empty labels")
    np.savetxt(path,np.column_stack([ids,target[ids]]),fmt=fmt)


def executable(mode):
    return ROOT/"target/release/examples"/("glyph_gesture" if mode=="shape" else "glyph_choice")


def run(folder,raw,mode,view,seed,fit=None,initial=None,tune=False):
    exe=executable(mode)
    cmd=[exe,"--view",view,"--device","wgpu","--batch",str(BATCH),"--input",raw,
         "--out",folder,"--seed",str(seed)]
    if initial is not None:
        cmd.extend(["--initial",initial])
    if fit is not None:
        epochs=ADAPT if tune else PRETRAIN
        cmd.extend(["--labels",fit,"--epochs",str(epochs),"--lr",".00065" if tune else ".0014"])
    subprocess.run(cmd,check=True)
    if fit is not None:
        history=read(folder/"training.json")
        if len(history)!=epochs or any(
            row["epoch"]!=i or Path(row["input"])!=raw or Path(row["labels"])!=fit or
            row["view"]!=view or row["seed"]!=seed or row["device"]!="wgpu" or
            row["initial"]!=(str(initial) if initial is not None else None)
            for i,row in enumerate(history,1)):
            raise ValueError("wrong gesture checkpoint")
        return folder/f"epoch-{epochs:03}.bpk"


def infer(folder,part,raw,meta,model,mode,view,seed):
    destination=folder/f"{part}.f32"
    run(destination,raw,mode,view,seed,initial=model)
    heads=len(TAGS)+2 if mode=="shape" else 2
    x=np.fromfile(destination,"<f4").reshape(len(meta),heads).astype(float)
    if not np.isfinite(x).all():
        raise ValueError("nonfinite gesture net")
    if mode=="binary":
        return x[np.arange(len(x)),family(meta)][:,None]
    z=logsumexp(x[:,1:len(TAGS)],axis=1)-x[:,0]
    return np.column_stack([z,x[:,:len(TAGS)],.5+.2*x[:,-2],x[:,-1]/7.])


def train(root,mode,view,replica,stage):
    home=root/GROUP
    key=f"{mode}-{view}-{replica}"
    folder=home/key
    seed=SEED+replica*101
    spec={"seed":seed,"train":PRETRAIN,"tune":ADAPT,"mode":mode,"view":view,
          "device":digest(executable(mode)),"batch":BATCH,
          "input":{p:digest(home/p/"data.json") for p in PARTS}}
    if stage in ("all","fit"):
        folder.mkdir()
        x,meta,v,_=read_data(root,"train")
        labels=folder/"train.txt"
        write_labels(labels,meta,v,mode)
        base=run(folder/"base",Path(x.filename),mode,view,seed,fit=labels)
        save_json(folder/"pretrain.json",{"configuration":spec,"weights":digest(base),"labels":digest(labels)})
        if stage=="fit":
            return
    base=folder/f"base/epoch-{PRETRAIN:03}.bpk"
    if read(folder/"pretrain.json")!={"configuration":spec,"weights":digest(base),"labels":digest(folder/"train.txt")}:
        raise ValueError("wrong preceding experiment")
    if stage in ("all","eval"):
        predictions={}
        for part in EVAL:
            x,meta,v,_=read_data(root,part)
            predictions[part]=infer(folder/"base",part,Path(x.filename),meta,base,mode,view,seed)
        np.savez(folder/"prior.npz",**predictions)
        if stage=="eval":
            return
    doc=read(root/"omission/data.json")
    x,meta,valid,_=read_data(root,"gj")
    a,b,c,_=read_data(root,"peer")
    # Use only the calibration partition as further counterexamples. In
    # particular it includes genuine short strokes absent from MJ.
    keep=np.flatnonzero(c&(b[:,2]==-2))
    joined=np.vstack([meta,b[keep]])
    raw=folder/"adapt.raw"
    if raw.exists():
        raise FileExistsError(raw)
    with raw.open("wb") as handle:
        x.tofile(handle)
        a[keep].tofile(handle)
    out=np.full((len(meta),len(TAGS)+3 if mode=="shape" else 1),np.nan)
    votes=[]
    stats=[]
    for k in range(FOLDS):
        fit,study,query=split(meta,valid,k)
        _,_,hold=indices(doc,k)
        gids=meta[:,0].astype(int)
        if not np.array_equal(query,np.isin(gids,hold)):
            raise ValueError("cross-fitting leak")
        fit&=np.asarray(doc["valid"])[gids]
        dest=folder/f"fold{k}"
        labels=folder/f"fold{k}.txt"
        write_labels(labels,joined,np.r_[fit,np.ones(len(keep),bool)],mode)
        model=run(dest,raw,mode,view,seed+1+k,fit=labels,initial=base,tune=True)
        gx=infer(dest,"gj",Path(x.filename),meta,model,mode,view,seed)
        px=infer(dest,"peer",Path(a.filename),b,model,mode,view,seed)
        out[query]=gx[query]
        votes.append(px)
        stats.append({"k":k,"train":int(fit.sum()),"peer":len(keep),"study":int(study.sum()),
            "query":int(query.sum()),"weights":digest(model),"labels":digest(labels),
            "history":digest(dest/"training.json")})
    if not np.isfinite(out).all():
        raise ValueError("incomplete scores")
    np.savez(folder/"held.npz",gj=out,peer=np.mean(votes,axis=0),peer_by_fold=votes)
    save_json(folder/"result.json",{"config":spec,"prior":digest(folder/"prior.npz"),
        "held":digest(folder/"held.npz"),"folds":stats})
    raw.unlink()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("mode",choices=("binary","shape"))
    parser.add_argument("view",choices=("paired","context","guide"))
    parser.add_argument("--replica",type=int,default=0)
    parser.add_argument("--stage",choices=("all","fit","eval","adapt"),default="all")
    args=parser.parse_args()
    train(args.root,args.mode,args.view,args.replica,args.stage)
