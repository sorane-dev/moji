"""Measure dot/curve reconstruction separately from false changes per glyph."""
import argparse
from pathlib import Path

import numpy as np
from comparison import read
from fault_net import threshold
from gesture_data import GROUP, PARTS, TAGS, read_data
from gesture_net import FOLDS, family, split
from metrics import save_json
from omission_data import indices
from prepare import digest
from sklearn.metrics import roc_auc_score

RATE=.005
SPLIT=4
NAMES=("short","sloped")
DIMS=len(TAGS)+3
BASELINES=("forest-geometry-0","forest-paired-0","binary-paired-0","shape-paired-0")


def read_scores(root,key):
    folder=root/GROUP/key
    doc=read(folder/"result.json")
    if doc["config"]["input"]!={part:digest(root/GROUP/part/"data.json") for part in PARTS}:
        raise ValueError("training samples changed")
    groups=read(root/"omission/data.json")
    for k,fold in enumerate(doc["folds"]):
        if fold["k"]!=k:
            raise ValueError("wrong fold order")
        indices(groups,k)
        if doc["config"]["mode"]!="forest":
            if fold["labels"]!=digest(folder/f"fold{k}.txt") or fold["history"]!=digest(folder/f"fold{k}/training.json") or fold["weights"]!=digest(folder/f'fold{k}/epoch-{doc["config"]["tune"]:03}.bpk'):
                raise ValueError("unexpected adaptation checkpoint")
    if len(doc["folds"])!=FOLDS:
        raise ValueError("missing fold")
    def load(name):
        p=folder/f"{name}.npz"
        if doc[name]!=digest(p):
            raise ValueError("altered estimates")
        with np.load(p,allow_pickle=False) as data:
            return {k:data[k] for k in data}
    return load("prior"),load("held")


def load_metadata(root,parts):
    out={}
    for k in parts:
        _,m,v,names=read_data(root,k)
        if k=="gj":
            doc=read(root/"omission/data.json")
            split(m,v,0)
            if not np.array_equal(np.asarray(doc["fold"])[m[:,0].astype(int)],m[:,2]):
                raise ValueError("query folds changed")
        out[k]=(m,v,names)
    return out


def independent(peer):
    m,v,names=peer
    # Choose once by character. No prediction is used for assignment.
    idnum=np.array([int(n[2:]) for n in names])[m[:,0].astype(int)]
    if not np.array_equal(idnum%5==0,m[:,2]==-2):
        raise ValueError("wrong GJ controls")
    calibrate=idnum%SPLIT==0
    allowed=v&(m[:,2]==-3)
    return allowed&calibrate,allowed&~calibrate,(idnum//5)%FOLDS


def grade(scores,meta,mask,cut=None):
    if scores.shape not in ((len(meta),1),(len(meta),DIMS)) or not np.isfinite(scores).all():
        raise ValueError("missing score(s)")
    probability=scores[:,0]
    positive=meta[:,7]>0
    normal=mask&~positive
    repair=mask&positive
    gids=meta[:,0].astype(int)
    unique,inv=np.unique(gids[normal],return_inverse=True)
    peaks=np.full(len(unique),-np.inf)
    np.maximum.at(peaks,inv,probability[normal])
    if cut is None:
        cut=threshold(peaks,RATE)
    pick=probability>cut
    doc={"n":int(mask.sum()),"recoverable":int(repair.sum()),"recover":int((repair&pick).sum()),
         "negative":int(normal.sum()),"false":int((normal&pick).sum()),"clean_glyphs":len(peaks),
         "alerts":int((peaks>cut).sum()),"cut":float(cut),
         "auc":float(roc_auc_score(positive[mask],probability[mask])) if normal.any() and repair.any() else None}
    if scores.shape[1]>1:
        tags=scores[:,1:-2]
        best=np.argsort(-tags[:,1:],axis=1,kind="stable")[:,:3]+1
        first=meta[:,7]==best[:,0]
        top=(meta[:,7,None]==best).any(axis=1)
        curves=mask&(meta[:,7]>=3)
        residual=(scores[:,-2:]-meta[:,8:10])*np.linalg.norm(meta[:,5:7]-meta[:,3:5],axis=1)[:,None]
        selected=curves&pick&first
        doc.update(taggable=int((repair&first).sum()),top3=int((repair&top).sum()),
            recovered_family=int((repair&first&pick).sum()),curves=int(curves.sum()),
            on_family=int(selected.sum()),handle_mae=float(np.mean(np.linalg.norm(residual[selected],axis=1))) if selected.any() else None,
            normal_mae=float(np.mean(np.abs(residual[selected,1]))) if selected.any() else None,
            close=int((selected&(np.linalg.norm(residual,axis=1)<=2.)).sum()))
    return doc


def adapted(held,peer):
    _,_,folds=independent(peer)
    # The adaptation for a GJ candidate is a single model. Use the same
    # protocol for controls rather than making them easier via five votes.
    values=held["peer_by_fold"]
    return values[folds,np.arange(len(folds))]


def run(root,key):
    prior,held=read_scores(root,key)
    data=load_metadata(root,PARTS[1:])
    peer=data["peer"]
    pm,_,_=peer
    gm,gv,_=data["gj"]
    cal,test,_=independent(peer)
    reports={}
    for mode in ("prior","adapted"):
        estimate=prior["peer"] if mode=="prior" else adapted(held,peer)
        query=prior["gj"] if mode=="prior" else held["gj"]
        modes={}
        for j,label in enumerate(NAMES):
            mask=family(pm)==j
            ref=grade(estimate,pm,mask&cal)
            cut=ref["cut"]
            case=grade(estimate,pm,mask&test,cut)
            known=grade(query,gm,gv&(gm[:,-1]==0)&(family(gm)==j),cut)
            cases=gv&(gm[:,-1]==(j+1))
            candidate=query[cases,0]
            result={"calibration":ref,"unseen":case,"unflagged":known,
                    "flagged":len(candidate),"alerts":int((candidate>cut).sum())}
            if mode=="prior":
                for k in PARTS[1:-2]:
                    m,v,_=data[k]
                    result[k]=grade(prior[k],m,v&(family(m)==j),cut)
            print(key,mode,label,"found",case["recover"],case["recoverable"],"false",case["alerts"],
                  case["clean_glyphs"],"family",case.get("recovered_family"),"known",
                  known["recover"],known["recoverable"],"flagged",result["alerts"],result["flagged"],flush=True)
            modes[label]=result
        reports[mode]=modes
    folder=root/GROUP/key
    save_json(folder/"metrics.json",{"source":digest(folder/"result.json"),"rate":RATE,"split":SPLIT,"results":reports})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("models",nargs="+")
    a=p.parse_args()
    for model in a.models:
        run(a.root,model)
