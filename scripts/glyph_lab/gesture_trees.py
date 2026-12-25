"""Compare image-based stroke inference to a geometry-only control.

Withhold all family and handle targets from the feature computation.
Report both an MJ-only transfer and five grouped adaptations to GJ.
"""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from gesture_data import GROUP,PARTS,TAGS,read_data
from gesture_net import FOLDS,split
from metrics import save_json
from omission_data import indices
from prepare import digest
from scipy.special import logsumexp
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor

SEED=912097
TREES=96
CAP=4200


def geometry(m):
    start,end=m[:,3:5],m[:,5:7]
    e=end-start
    length=np.linalg.norm(e,axis=1)
    vector=e/length[:,None]
    return np.column_stack([length,vector,e,(start+end)*.5,np.abs(vector)]).astype(np.float32)


def pooling(values):
    x=values.astype(np.float32)/255.
    base=x[:,6]
    guide=x[:,7]
    diff=guide-base
    signal=np.stack([base,guide,diff,np.maximum(0,diff)],axis=1)
    maps=signal.reshape(len(x),4,6,8,6,8).mean(axis=(3,5)).reshape(len(x),-1)
    # The marginal profiles describe the visible ink along the chord.
    residual=np.abs(diff)
    axis=np.arange(48)/47-.5
    mass=np.maximum(residual.sum(axis=1),1.)
    center=(axis[None,:,None]*residual).sum(1)/mass
    return np.column_stack([maps,mass[:,::3],center[:,::3],residual.mean(2)[:,::3]]).astype(np.float32)


def features(raw,m,view):
    a=geometry(m)
    if view=="geometry":
        return a
    if view!="paired":
        raise ValueError("unexpected measurement")
    visual=np.concatenate([pooling(raw[i:i+256]) for i in range(0,len(raw),256)])
    return np.column_stack([a,visual])


class Trees:
    def __init__(self,x,m,seed):
        if len(x)!=len(m) or not len(x):
            raise ValueError("empty tree instances")
        labels=m[:,7].astype(int)
        params={"random_state":seed,"n_estimators":TREES,"min_samples_leaf":2,
                "max_features":"sqrt","n_jobs":1}
        self.tag=ExtraTreesClassifier(**params).fit(x,labels)
        mask=labels>=3
        # No handle is observed on a straight line or dot.
        self.shape=ExtraTreesRegressor(**params).fit(x[mask],m[mask,8:10])

    def predict(self,x):
        p=self.tag.predict_proba(x)
        weights=np.full((len(x),len(TAGS)),.00025)
        weights[:,self.tag.classes_]+=p
        logits=np.log(weights)
        score=logsumexp(logits[:,1:],axis=1)-logits[:,0]
        return np.column_stack([score,logits,self.shape.predict(x)])


def run(root,view):
    start=monotonic()
    folder=root/GROUP/f"forest-{view}-0"
    folder.mkdir()
    x,m,v={},{},{}
    for part in PARTS:
        raw,meta,valid,_=read_data(root,part)
        m[part],v[part]=meta,valid
        x[part]=features(raw,meta,view)
    primary=Trees(x["train"][v["train"]],m["train"][v["train"]],SEED)
    np.savez(folder/"prior.npz",**{p:primary.predict(x[p]) for p in PARTS[1:]})
    print("pretrain",view,len(m["train"]),round(monotonic()-start,2),flush=True)
    peer=m["peer"]
    cal=(peer[:,2]==-2)&v["peer"]
    sample=np.random.default_rng(SEED).choice(np.flatnonzero(v["train"]),CAP,replace=False)
    query=m["gj"]
    doc=read(root/"omission/data.json")
    out=np.full((len(query),len(TAGS)+3),np.nan)
    others=[]
    training=[]
    for k in range(FOLDS):
        fit,_,hold=split(query,v["gj"],k)
        _,_,valid=indices(doc,k)
        glyphs=query[:,0].astype(int)
        if not np.array_equal(hold,np.isin(glyphs,valid)):
            raise ValueError("bad cross-fitting")
        fit&=np.asarray(doc["valid"])[glyphs]

        def mix(fields):
            return np.concatenate([fields["train"][sample],fields["peer"][cal],fields["gj"][fit]])

        model=Trees(mix(x),mix(m),SEED+k+1)
        out[hold]=model.predict(x["gj"][hold])
        others.append(model.predict(x["peer"]))
        training.append({"k":k,"train":int(fit.sum()),"peer":int(cal.sum()),"query":int(hold.sum())})
        print(k,training[-1],round(monotonic()-start,2),flush=True)
    if not np.isfinite(out).all():
        raise ValueError("missing predictions")
    np.savez(folder/"held.npz",gj=out,peer=np.mean(others,axis=0),peer_by_fold=others)
    save_json(folder/"result.json",{"config":{"seed":SEED,"view":view,"mode":"forest",
        "trees":TREES,"sample":CAP,"input":{p:digest(root/GROUP/p/"data.json") for p in PARTS}},
        "folds":training,"prior":digest(folder/"prior.npz"),"held":digest(folder/"held.npz")})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("view",choices=("geometry","paired"))
    a=p.parse_args()
    run(a.root,a.view)
