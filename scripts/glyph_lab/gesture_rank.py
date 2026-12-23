"""Select a candidate using learned agreement after actual glyph rendering.

The independent-peer model fits only the calibration peers and MJ validation.
For each GJ fold, the held-back study group is the ONLY source of rank labels
and safety thresholds. The model for that fold never trains on its queries.
"""
import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fault_net import threshold
from gesture_data import GROUP,read_data
from gesture_eval import independent,NAMES,RATE
from gesture_net import family,split,FOLDS
from gesture_otf import evaluate
from gesture_rank_data import NAME,PARTS,STRIDE,configuration
from gesture_shape import replace
from metrics import save_json
from prepare import digest
from sklearn.ensemble import ExtraTreesRegressor,HistGradientBoostingRegressor
from terminal_data import source

LABEL="reranked"
SEED=347501
METHODS=("top","context","forest","first","trees","boost","blend","gated")


def read_candidates(root,part,fold=None):
    directory=root/GROUP/NAME/(f"gj{fold}" if part=="gj" else part)
    info=read(directory/"manifest.json")
    if info["config"]!=configuration(root,part,fold):
        raise ValueError("candidate data changed")
    raw={}
    for j,expected in enumerate(info["blocks"]):
        path=directory/f"s{j*STRIDE:05}.npz"
        if digest(path)!=expected:
            raise ValueError("stale ranking block")
        with np.load(path,allow_pickle=False) as f:
            for k in f:
                raw.setdefault(k,[]).append(f[k])
    data={k:np.concatenate(values) for k,values in raw.items()}
    unique,offset=np.unique(data["owner"],return_index=True)
    if (len(unique)!=info["n"] or not np.array_equal(unique,data["ids"]) or
        not np.array_equal(offset,np.flatnonzero(data["tags"]==0)) or
        np.any(np.diff(data["owner"])<0)):
        raise ValueError("unrecognised alternatives")
    data["offset"]=offset
    data["end"]=np.r_[offset[1:],len(data["owner"])]
    data["source"]=digest(directory/"manifest.json")
    return data


def verify_roles(root,part,meta,d,fold=None):
    m,v,names=meta
    idx=d["ids"]
    if part=="gj":
        _,cal,test=split(m,v,fold)
        groups=read(root/"omission/data.json")
        cal&=np.array(groups["valid"])[m[:,0].astype(int)]
        test&=v
    elif part=="peer":
        cal,test,_=independent(meta)
    else:
        empty=np.zeros(len(m),bool)
        cal,test=(v,empty) if part=="validation" else (empty,v)
    if (set(m[cal,0])&set(m[test,0]) or
        not np.array_equal(idx[d["roles"]==1],np.flatnonzero(cal)) or
        not np.array_equal(idx[d["roles"]==2],np.flatnonzero(test))):
        raise ValueError("inconsistent ranking split")
    return cal,test


def calibrate(d,m,use):
    groups=family(m)
    ids=d["ids"]
    cuts=[]
    for j in range(2):
        negative=use[ids]&(groups[ids]==j)&(m[ids,7]==0)
        glyphs,inverse=np.unique(m[ids[negative],0],return_inverse=True)
        peaks=np.full(len(glyphs),-np.inf)
        np.maximum.at(peaks,inverse,d["alert"][negative])
        cut=threshold(peaks,RATE)
        cuts.append({"cut":cut,"glyphs":len(peaks),"flagged":int((peaks>cut).sum())})
    return cuts


def inputs(d):
    q=d["features"].astype(np.float64)
    offset=d["offset"]
    length=d["end"]-offset
    if not np.all((q[:,-1]==0)|(q[:,-1]==1)) or q.shape[1]!=132:
        raise ValueError("unknown candidate layout")
    # Compare the relative support in one set as well as absolute values.
    which=np.r_[37:40,53:76,83:131]
    cols=q[:,which]
    center=np.add.reduceat(cols,offset,axis=0)/length[:,None]
    return np.column_stack((q,cols-np.repeat(center,length,axis=0))).astype(np.float32)


def train_block(d,m,cal):
    index=d["owner"]
    selected=cal[index]&d["ok"]&(m[index,7]>0)
    if np.any(np.isin(index[selected],d["ids"][d["roles"]!=1])):
        raise ValueError("query labels in rank learner")
    # Positive-only rewards: match across four sizes, avoid missing any dot,
    # and prefer close shapes and a correct family when topology ties.
    truth=d["outcomes"]
    rewards=truth[:,0]+.36*truth[:,2]-.55*truth[:,3]-.16*truth[:,4]+.28*np.exp(-65*(1.-truth[:,1]))
    offset=d["offset"]
    n=d["end"]-offset
    group=np.add.reduceat(rewards,offset)/n
    target=rewards-np.repeat(group,n)
    return inputs(d)[selected],target[selected]


def learn(data,seed):
    x,y=[np.concatenate(cols) for cols in zip(*data,strict=True)]
    if not len(x) or not np.isfinite(y).all():
        raise ValueError("no usable candidate outcomes")
    trees=ExtraTreesRegressor(n_estimators=110,min_samples_leaf=4,max_features=.23,random_state=seed,n_jobs=1).fit(x,y)
    boost=HistGradientBoostingRegressor(max_iter=85,learning_rate=.08,max_leaf_nodes=15,l2_regularization=2.,
        early_stopping=False,random_state=seed).fit(x,y)
    return trees,boost


def disagreements(d,top,*,distance=2.):
    """Decide if another render could matter from proposed pen geometry alone.

    A two-unit handle difference means one unit at the quadratic midpoint.
    Ignore synthetic perturbations. Only the context and two image predictors
    can cause the expensive second assessment to be requested.
    """
    q=d["features"]
    if len(top)!=len(d["offset"]) or q.shape[1]<57:
        raise ValueError("bad candidate groups")
    models=np.any(q[:,54:57]>0,axis=1)
    parent=np.repeat(top,d["end"]-d["offset"])
    movement=np.linalg.norm(q[:,35:37]-q[parent,35:37],axis=1)*q[:,6]
    changed=(q[:,34]!=q[parent,34])|(movement>=distance)
    return np.logical_or.reduceat(models&changed,d["offset"])


def decisions(d,m,cuts,models):
    # No access to d["outcomes"] or the hidden original parameters here.
    x=inputs(d)
    ids=d["ids"]
    categories=family(m[ids])
    alert=d["alert"]>np.asarray([r["cut"] for r in cuts])[categories]
    def pick(z):
        scores=np.where(d["features"][:,-1]==0,z,-np.inf)
        result=d["offset"].copy()
        for j in np.flatnonzero(alert):
            a,b=result[j],d["end"][j]
            choice=int(np.argmax(scores[a:b]))
            if scores[a+choice]>-np.inf:
                result[j]=a+choice
        return result
    et,gb=(model.predict(x) for model in models)
    # The 9 proposal-source flags follow 9 geometry, count/logit, 10 prior
    # signals, 13 logits, 5 coordinates/scores, and a one-hot tag.
    support=21+13+5+13
    result={key:pick(x[:,support+col]) for key,col in (("top",1),("context",2),("forest",5),("first",3))}
    result.update(trees=pick(et),boost=pick(gb),blend=pick(.48*et+.52*gb))
    active=disagreements(d,result["top"])
    result["gated"]=np.where(active,result["blend"],result["top"])
    return alert,result,.48*et+.52*gb

def count(d,m,test,results,excluded=None):
    ids=d["ids"]
    initial=d["offset"]
    observed=test[ids]&(m[ids,-1]==0 if excluded is not None else True)
    positive=observed&(m[ids,7]>0)&d["ok"][initial]
    negative=observed&(m[ids,7]==0)
    stats={}
    for key,i in dict(chord=initial,**results).items():
        y=d["outcomes"][i[positive]]
        # Line examples are evaluated from their actual untouched KAGE
        # programme in the final proof, not from this neutral-chord probe.
        stats[key]={"eligible":len(y),"pass":int(y[:,0].sum()),"lost":int(y[:,3].sum()),"tag":int(y[:,2].sum()),
                    "controls":int(negative.sum()),"modified":int(np.count_nonzero(d["tags"][i[negative]]))}
    return stats


def records(d,m,test,lines,names,options,fold,method="blend"):
    result=[]
    alerts=[]
    families=family(m)
    mask,choice,utilities=options
    for j in np.flatnonzero(test[d["ids"]]):
        idx=d["ids"][j]
        i,k=map(int,m[idx,:2])
        true=lines[i].split("$")[k]
        is_positive=bool(m[idx,7])
        flat=replace(true,0,.5,0.) if is_positive else true
        selected=choice[method][j]
        start=d["offset"][j]
        predicted=str(d["pen"][selected]) if selected!=start else flat
        row={"id":names[i],"i":i,"pen":k,"original":true,"flat":flat,"predicted":predicted,
             "positive":is_positive,"modified":predicted!=flat,"group":NAMES[families[idx]],
             "flat_score":float(d["alert"][j]),"activated":bool(mask[j]),"fold":fold,
             "utility":float(utilities[selected]-utilities[start]),"flag":int(m[idx,-1])}
        if fold is not None and row["flag"]:
            a,b=start,d["end"][j]
            row["options"]=[{"candidate":str(d["pen"][l]),"score":float(utilities[l]-utilities[a])}
                    for l in np.argsort(-utilities[a:b],kind="stable")+a if l!=a]
            alerts.append(row)
        else:
            result.append(row)
    return result,alerts


def fit_source(root):
    data=[]
    files={}
    for k in ("peer","validation"):
        block=read_candidates(root,k)
        meta=read_data(root,k)[1:]
        cal,_=verify_roles(root,k,meta,block)
        data.append(train_block(block,meta[0],cal))
        if k=="peer":
            cuts=calibrate(block,meta[0],cal)
        files[k]=block["source"]
    return learn(data,SEED),cuts,files


def study(root,part,action,method="blend"):
    start=monotonic()
    label=LABEL if method=="blend" else f"{LABEL}-{method}"
    folder=root/GROUP/label
    folder.mkdir(exist_ok=True)
    meta=read_data(root,part)[1:]
    m,_,names=meta
    rows,lines,deps,_=source(root,part)
    if [row["id"] for row in rows]!=names:
        raise ValueError("wrong source order")
    folds=range(FOLDS) if part=="gj" else (None,)
    examples=[];queries=[];audit=[];total={}; trained={}
    if part!="gj":
        models,cuts,trained=fit_source(root)
    for k in folds:
        d=read_candidates(root,part,k)
        cal,test=verify_roles(root,part,meta,d,k)
        if k is not None:
            cuts=calibrate(d,m,cal)
            models=learn([train_block(d,m,cal)],SEED+1+k)
        choices=decisions(d,m,cuts,models)
        stats=count(d,m,test,choices[1],excluded=k)
        eligible=choices[0]&test[d["ids"]]
        requests=disagreements(d,choices[1]["top"])&eligible
        more={"activated":int(eligible.sum()),"requested":int(requests.sum()),
              "bypassed":int((eligible&~requests).sum()),
              "changed":int(np.count_nonzero(requests&(choices[1]["top"]!=choices[1]["gated"])))}
        audit.append({"fold":k,"cutoffs":cuts,"source":d["source"],"comparison":stats,"routing":more})
        for key,value in stats.items():
            total.setdefault(key,Counter()).update(value)
        items,alerts=records(d,m,test,lines,names,choices,k,method)
        examples.extend(items)
        queries.extend(alerts)
        print(part,k,[s["pass"] for s in stats.values()],len(alerts),round(monotonic()-start,1),flush=True)
    if len({(r["id"],r["pen"]) for r in examples+queries})!=len(examples)+len(queries):
        raise ValueError("repeated held-out result")
    sort=lambda r:(r["i"],r["pen"])
    examples.sort(key=sort);queries.sort(key=sort)
    counts={}
    for name in NAMES:
        controls=[r for r in examples if not r["positive"] and r["group"]==name]
        counts[name]={"eligible":len({r["id"] for r in controls}),
            "alerts":len({r["id"] for r in controls if r["modified"]}),
            "suspect":sum(r["group"]==name for r in queries),
            "hits":sum(r["group"]==name and r["modified"] for r in queries)}
    path=folder/f"ranking-{part}.json"
    save_json(path,{"audit":audit,"calibration":trained,"total":total,"controls":counts,"potential":queries,
                    "records":examples,"rate":RATE,"seed":SEED,"method":method})
    print(part,"comparison",{k:v["pass"] for k,v in total.items()},counts,flush=True)
    if action:
        evaluate(folder/f"otf-{part}.json",part,label,digest(path),lines,deps,examples)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=[k for k in PARTS if k!="validation"])
    p.add_argument("--no-proof",action="store_true")
    p.add_argument("--method",choices=METHODS,default="blend")
    a=p.parse_args()
    for name in a.parts:
        study(a.root,name,not a.no_proof,a.method)
