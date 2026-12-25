"""Select an acquisition rule on reserved validation glyphs only.

The simulated analysis reports remaining baseline failures assuming a perfect
edit on each requested grid. Actual rendering and regressions are tested in
the separate panels export. Fixed-size schedules get the same number of views.
"""
import argparse
from itertools import product
from pathlib import Path

import numpy as np
from adaptive import ranking
from comparison import read
from large_input import QUERY
from metrics import save_json
from panels_data import GROUP, LEVELS, PARTS
from panels_features import BLOCK,batches
from panels_net import load,signature,evidence
from peer_bridge import policy as parent
from prepare import digest

BUDGETS=(0,1,2,3,4,5,6,8,10,12)
METHODS=("dense","tails","wide","flat","sharp","rounded")
SETTINGS=list(product(METHODS,(0.,.2,.6,1.),(.0,.1,.5),(.5,1.,2.,4.)))


def priorities(features,old,params):
    kind,raw_weight,mix,factor=params
    if (features.shape!=(len(old),len(LEVELS),8) or not np.isfinite(features).all()
        or np.any(features<0) or kind not in METHODS or factor<=0):
        raise ValueError("unexpected risk features")
    strong,adjacent,distant,uncertain,prior,edge,margin,rounding=np.moveaxis(features,-1,0)
    main={"dense":strong,"tails":.7*strong+.3*margin,"wide":margin,
          "flat":.75*strong+.25*prior,"sharp":uncertain,
          "rounded":.86*strong+.09*edge+.05*rounding}[kind]
    total=main+mix*(adjacent+.006*distant)
    index=[LEVELS.index(s) for s in QUERY]
    total=total.copy()
    total[:,index]=(1.-raw_weight)*total[:,index]+raw_weight*old
    return total*factor**(np.asarray(LEVELS)/128.)


def simulate(ranks,truth):
    n=len(truth)
    if ranks.shape!=(n,len(LEVELS)) or truth.shape!=(*ranks.shape,2):
        raise ValueError("misaligned acquisition and truth")
    losses=[]
    for b in BUDGETS:
        remains=(ranks>=n*b)
        delta,missing=[int((remains&truth[:,:,j]).any(1).sum()) for j in (0,1)]
        losses.append([n-delta,missing])
    return losses


def file_data(root,part):
    src=root/GROUP/part
    log=read(src/"evidence.json")
    path=src/"evidence.npy"
    if (log["features"]!=digest(src/"features.json") or log["model"]!=signature(root)
        or log["output"]!=digest(path)):
        raise ValueError("inconsistent acquisition model inputs")
    raw=read(src/"seed.json")
    return np.load(path,allow_pickle=False),np.asarray(raw["priority"])


def setting(root):
    return {"model":signature(root),"parent":parent(root)[1],"levels":list(LEVELS),
            "budgets":list(BUDGETS),"schema":1}


def policy(root):
    file=root/GROUP/"selection.json"
    doc=read(file)
    if doc["config"]!=setting(root) or tuple(doc["winner"]) not in SETTINGS:
        raise ValueError("unknown panel ranking rule")
    return doc["winner"],digest(file)


def calibrate(root):
    folder=root/GROUP/"validation"
    features,old=file_data(root,"validation")
    truth=np.asarray(read(folder/"features.json")["failures"],bool)
    trials=[]
    for option in SETTINGS:
        q=simulate(ranking(priorities(features,old,option)),truth)
        objective=sum((len(truth)-n+6*lost)*(1+.6*b*b) for b,(n,lost) in zip(BUDGETS,q,strict=True))
        trials.append({"config":list(option),"loss":objective,"kept":q})
    chosen=min(trials,key=lambda r:r["loss"])
    frequency=np.asarray(read(root/GROUP/"fit/features.json")["failures"])[:,:,0].mean(0)
    result={"config":setting(root),"winner":chosen["config"],"candidates":trials,
        "validation":digest(folder/"evidence.json"),"fixed":frequency.tolist()}
    path=root/GROUP/"selection.json"
    if path.exists():
        raise FileExistsError(path)
    save_json(path,result)
    print("winner",chosen,flush=True)


def predict(root,paths,raw,old):
    models=load(root)
    choice,_=policy(root)
    out=[]
    for j,ids,x,_,_ in batches(paths,raw):
        ids[:,0]-=j*len(LEVELS)
        n=min(len(raw)-j,BLOCK)
        out.append(evidence(models,n,ids,x))
    return priorities(np.concatenate(out),old,choice)


def inspect(root,part):
    vector,old=file_data(root,part)
    choice,token=policy(root)
    weights=priorities(vector,old,choice)
    fixed=read(root/GROUP/"selection.json")["fixed"]
    policies={"ascending":np.broadcast_to(-np.arange(len(LEVELS)),weights.shape),
              "fixed":np.broadcast_to(fixed,weights.shape),
              "integral":vector[:,:,4],"quadratic":vector[:,:,7],
              "network":vector[:,:,0],"adaptive":weights}
    folder=root/GROUP/part
    truth=np.asarray(read(folder/"features.json")["failures"],bool)
    tables={}
    for k,z in policies.items():
        table=simulate(ranking(z),truth)
        tables[k]=table
        print(part,k,[t[0] for t in table],flush=True)
    save_json(folder/"simulated.json",{"selection":token,"evidence":digest(folder/"evidence.json"),
             "cohort":part,"size":len(truth),"results":tables})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=("select",*PARTS))
    args=p.parse_args()
    for part in args.parts:
        if part=="select":
            calibrate(args.root)
        else:
            inspect(args.root,part)
