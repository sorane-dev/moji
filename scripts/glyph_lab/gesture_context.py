"""Predict a damaged stroke using unchanged neighbours and registered ink.

Training sees GJ in three of five alias groups, calibration sees one, and
the last group supplies the queries. For MJ and independent peers use only
MJ training data and the designated adaptation peers. Never use a style or
source-programme descriptor computed before removing the target stroke.
"""
import argparse
import math
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from gesture_data import GROUP,TAGS,read_data
from gesture_eval import independent
from gesture_net import split
from gesture_trees import geometry,pooling
from metrics import save_json
from omission_data import FOLDS,indices
from prepare import digest
from scipy.special import logsumexp
from sklearn.ensemble import ExtraTreesClassifier,ExtraTreesRegressor
from terminal_data import source

SEED=89413
NAME="neighbours"
TREES=144
MINIMUM=40


def distance(p,q):
    return math.hypot(p[0]-q[0],p[1]-q[1])


def neighbours(remaining,xy):
    """The visible drawing's pen ends relative to each end of the chord."""
    a,b=xy[:2],xy[2:]
    stats=Counter()
    near=[]
    for pen in remaining:
        parts=pen.split(":")
        k=int(parts[0])%100
        stats["all"]+=1
        if k in (0,99) or len(parts)<7:
            continue
        stroke=":".join([str(k),*parts[1:3]])
        category=TAGS.index(stroke) if stroke in TAGS else 0 if k==1 else len(TAGS)
        stats[category]+=1
        p,q=[tuple(map(float,f)) for f in (parts[3:5],parts[-2:])]
        dx,dy=q[0]-p[0],q[1]-p[1]
        kind=0 if abs(dx)>=5*abs(dy) else 1 if abs(dy)>=5*abs(dx) else 2
        stats[("style",kind)]+=1
        stats["noninteger"]+=any(x%1 for x in p+q)
        near.append((p,q,kind,stroke))
    n=max(1,len(near))
    row=[len(remaining),len(near),stats["noninteger"]/n]
    for tag in (*range(len(TAGS)+1),*(("style",j) for j in range(3))):
        row.extend((stats[tag],stats[tag]/n))
    for point in (a,b):
        closest=sorted((distance(position,point),side,kind) for p,q,kind,_ in near for side,position in enumerate((p,q)))
        row.extend(sorted([d for d,_,_ in closest]+[300.]*4)[:4])
        row.extend(sum(d<=cut for d,_,_ in closest) for cut in (1,4,8,12,20))
        for j in range(2):
            for t in range(3):
                row.append(next((d for d,side,k in closest if j==side and k==t),300.))
    return row


def features(raw,meta,lines):
    z=geometry(meta)
    pt=meta[:,3:7]
    row=[]
    for v in meta:
        i,j=map(int,v[:2])
        pens=lines[i].split("$")
        del pens[j]
        row.append(neighbours(pens,v[3:7]))
    extra=[]
    for start in range(0,len(raw),300):
        x=raw[start:start+300]
        base=pooling(x)
        diff=x[:,7].astype(float)-x[:,6]
        guide=np.maximum(0.,diff)/255.
        foil=np.maximum(0.,-diff)/255.
        axis=np.arange(48,dtype=np.float32)-23.5
        maps=[]
        for plane in (guide,foil):
            slices=plane.reshape(-1,48,8,6).mean(3)
            weight=np.maximum(slices.sum(1),.005)
            center=(slices*axis[None,:,None]).sum(1)/weight
            avg=(slices*np.abs(axis[None,:,None]-center[:,None,:])).sum(1)/weight
            maps.extend((weight,center,avg))
        extra.append(np.column_stack([base,*maps]))
    return np.column_stack((z,pt,np.abs(pt-np.rint(pt)),row,np.concatenate(extra))).astype(np.float32)


def table(root,part):
    raw,m,v,names=read_data(root,part)
    rows,lines,_,_=source(root,part)
    if [r["id"] for r in rows]!=names:
        raise ValueError("incorrect name order")
    folder=root/GROUP/NAME/"features"
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/f"{part}.npy"
    stamp=folder/f"{part}.json"
    config={"meta":digest(root/GROUP/part/"data.json"),"schema":2}
    if not stamp.exists():
        x=features(raw,m,lines)
        np.save(path,x)
        save_json(stamp,{"config":config,"features":digest(path)})
        print(part,len(m),x.shape,flush=True)
    if read(stamp)!={"config":config,"features":digest(path)}:
        raise ValueError("altered features")
    return np.load(path,allow_pickle=False),m,v,names

def predict(x,m,q,rows,seed):
    """A probability for each tag, a conditional handle and a prototype."""
    if x.ndim!=2 or len(m)!=len(x) or q.ndim!=2 or len(q)!=len(rows) or len(x)==0:
        raise ValueError("bad train/query shapes")
    labels=m[:,7].astype(int)
    params={"random_state":seed,"n_estimators":TREES,"min_samples_leaf":1,
            "max_features":"sqrt","n_jobs":1}
    classifier=ExtraTreesClassifier(**params).fit(x,labels)
    prob=np.full((len(q),len(TAGS)),.00001)
    prob[:,classifier.classes_]+=classifier.predict_proba(q)
    handles=np.zeros((len(q),len(TAGS),2))
    handles[:,:,0]=.5
    for k in range(3,len(TAGS)):
        mask=labels==k
        if not np.any(mask):
            continue
        handles[:,k]=np.median(m[mask,8:10],0)
        if mask.sum()>=MINIMUM:
            reg=ExtraTreesRegressor(**dict(params,min_samples_leaf=2,n_estimators=96,max_features=.18))
            handles[:,k]=reg.fit(x[mask],m[mask,8:10]).predict(q)
    # Exact endpoint match is a possible geometric prior, never an override.
    nearest=defaultdict(Counter)
    for example in m:
        nearest[tuple(example[3:7])][tuple(example[7:10])]+=1
    prototypes=np.zeros((len(q),4))
    for j,pt in enumerate(rows[:,3:7]):
        hits=nearest.get(tuple(pt))
        if hits:
            key,n=hits.most_common(1)[0]
            prototypes[j]=(*key,n/hits.total())
    return np.log(prob),handles,prototypes


def scores(z,h):
    tag=np.argmax(z[:,1:],1)+1
    return np.column_stack((logsumexp(z[:,1:],axis=1)-z[:,0],z,h[np.arange(len(z)),tag]))


def provenance(root,parts):
    return {"parts":{k:digest(root/GROUP/NAME/"features"/f"{k}.json") for k in parts},
            "folds":digest(root/"omission/data.json"),"seed":SEED,"trees":TREES,
            "minimum":MINIMUM,"tags":list(TAGS),"schema":2}


def gj_fit(root):
    start=monotonic()
    dest=root/GROUP/NAME
    x,m,v,names=table(root,"gj")
    doc=read(root/"omission/data.json")
    gid=m[:,0].astype(int)
    stats=[]
    for k in range(FOLDS):
        train,study,query=split(m,v,k)
        _,b,c=indices(doc,k)
        valid=np.asarray(doc["valid"])[gid]
        if not np.array_equal(query,np.isin(gid,c)) or not np.all(np.isin(gid[study&valid],b)):
            raise ValueError("incorrect held-out assignment")
        train&=valid
        test=query|(m[:,2]==(k+1)%FOLDS)
        if np.any(train&test) or set(gid[train])&set(gid[test]):
            raise ValueError("held-back contamination")
        z,h,p=predict(x[train],m[train],x[test],m[test],SEED+k)
        file=dest/f"fold{k}.npz"
        np.savez(file,indices=np.flatnonzero(test),tags=z,handles=h,prototype=p)
        stats.append({"fold":k,"train":int(train.sum()),"study":int(study.sum()),"query":int(query.sum()),"digest":digest(file)})
        print(k,stats[-1],round(monotonic()-start,1),flush=True)
    save_json(dest/"gj.json",{"config":provenance(root,["gj"]),"scores":stats})


def source_fit(root):
    start=monotonic()
    parts=("peer","validation","test","confirm","reserve512")
    data={part:table(root,part) for part in (*parts,"train")}
    dest=root/GROUP/NAME
    x,m,v,_=data["train"]
    a,b,valid,names=data["peer"]
    fit=valid&(b[:,2]==-2)
    cal,test,_=independent((b,valid,names))
    if set(b[fit,0])&set(b[test|cal,0]):
        raise ValueError("leakage in peers")
    query=np.concatenate([data[k][0] for k in parts])
    info=np.concatenate([data[k][1] for k in parts])
    z,h,p=predict(np.vstack((x[v],a[fit])),np.vstack((m[v],b[fit])),query,info,SEED+FOLDS)
    pos=0
    records={}
    for k in parts:
        size=len(data[k][0])
        use=slice(pos,pos+size)
        path=dest/f"{k}.npz"
        np.savez(path,indices=np.arange(size),tags=z[use],handles=h[use],prototype=p[use])
        pos+=size
        records[k]=digest(path)
        print(k,size,round(monotonic()-start,1),flush=True)
    save_json(dest/"control.json",{"config":provenance(root,(*parts,"train")),"scores":records})


def readout(root,part,fold=None):
    folder=root/GROUP/NAME
    if part=="gj":
        record=read(folder/"gj.json")
        path=folder/f"fold{fold}.npz"
        stamp=record["scores"][fold]["digest"]
    else:
        record=read(folder/"control.json")
        stamp=record["scores"][part]
        path=folder/f"{part}.npz"
    if stamp!=digest(path) or record["config"]!=provenance(root,list(record["config"]["parts"])):
        raise ValueError("wrong context result")
    with np.load(path,allow_pickle=False) as f:
        return tuple(f[k] for k in ("indices","tags","handles","prototype"))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("gj","control"))
    a=p.parse_args()
    (gj_fit if a.part=="gj" else source_fit)(a.root)
