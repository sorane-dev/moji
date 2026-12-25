"""Allocate the same number of source pixels as a fixed-grid acquisition."""
import argparse
from itertools import product
from pathlib import Path

import numpy as np
from adaptive import ranking
from comparison import read
from metrics import save_json
from panels_data import GROUP,LEVELS
from panels_policy import file_data,policy,priorities
from prepare import digest

COST=np.asarray(LEVELS,dtype=np.int64)**2
PRICES=(1,2,3,4,5,6,7,8,9,10)
OPTIONS=list(product((1.,.75,1.25,.5,1.5,.25),(0.,.5,1.,2.,.25,4.)))


def allowance(fixed,k,n):
    if (not 0<=k<=len(LEVELS) or int(k)!=k or n<1 or len(fixed)!=len(LEVELS)
        or not np.isfinite(fixed).all()):
        raise ValueError("unknown fixed-grid reference")
    selected=np.argsort(-np.asarray(fixed),kind="stable")[:int(k)]
    return int(COST[selected].sum())*n


def unit_price(scores,chosen):
    exponent,clip=chosen
    if (scores.ndim!=2 or scores.shape[1]!=len(COST) or not np.isfinite(scores).all()
        or np.any(scores<0) or tuple(chosen) not in OPTIONS):
        raise ValueError("unexpected priority or cost model")
    value=scores if clip==0 else -np.expm1(-scores*clip)
    return value/(COST/COST[0])**exponent


def allocate(scores,limit):
    """Greedy acquisition, skipping a request that cannot fit the remaining budget."""
    if (scores.ndim!=2 or scores.shape[1]!=len(COST) or not np.isfinite(scores).all()
        or not 0<=limit<=len(scores)*COST.sum() or int(limit)!=limit):
        raise ValueError("invalid image budget")
    order=np.argsort(-scores.ravel(),kind="stable")
    costs=COST[order%len(LEVELS)]
    count=int(np.searchsorted(costs.cumsum(),limit,side="right"))
    change=limit-int(costs[:count].sum())
    chosen=np.zeros(len(order),bool)
    chosen[:count]=True
    while change>=COST[0]:
        candidates=np.flatnonzero((~chosen)&(costs<=change))
        if not len(candidates):
            break
        i=candidates[0]
        chosen[i]=True
        change-=int(costs[i])
    ranks=np.empty_like(order)
    ranks[np.r_[order[chosen],order[~chosen]]]=np.arange(len(order))
    return ranks.reshape(scores.shape),int(chosen.sum())


def test(scores,truth,fixed):
    results={}
    for b in PRICES:
        budget=allowance(fixed,b,len(scores))
        ranks,count=allocate(scores,budget)
        remains=(ranks>=count)
        failed,lost=[int((remains&truth[:,:,j]).any(1).sum()) for j in (0,1)]
        results[b]=[len(scores)-failed,lost,count]
    return results


def train(root):
    model,token=policy(root)
    target=root/GROUP/"validation"
    truth=np.asarray(read(target/"features.json")["failures"],bool)
    fixed=read(root/GROUP/"selection.json")["fixed"]
    scores=priorities(*file_data(root,"validation"),model)
    trials=[]
    for opt in OPTIONS:
        record=test(unit_price(scores,opt),truth,fixed)
        err=sum((len(scores)-ok+5*lost)*(b+1)**1.5 for b,(ok,lost,_) in record.items())
        trials.append({"config":list(opt),"loss":err,"results":record})
    choice=min(trials,key=lambda a:a["loss"])
    file=root/GROUP/"cost.json"
    if file.exists():
        raise FileExistsError(file)
    save_json(file,{"parent":token,"prices":list(PRICES),"winner":choice["config"],"trials":trials,
                    "inputs":digest(target/"evidence.json")})
    print("calibrated",choice,flush=True)


def cost_policy(root):
    path=root/GROUP/"cost.json"
    doc=read(path)
    if (doc["parent"]!=policy(root)[1] or doc["prices"]!=list(PRICES)
        or tuple(doc["winner"]) not in OPTIONS
        or doc["winner"]!=min(doc["trials"],key=lambda t:t["loss"])["config"]):
        raise ValueError("different cost calibration")
    return doc["winner"],digest(path)


def inspect(root,part):
    model,_=policy(root)
    scores=priorities(*file_data(root,part),model)
    cfg,token=cost_policy(root)
    values=unit_price(scores,cfg)
    fixed=read(root/GROUP/"selection.json")["fixed"]
    truth=np.asarray(read(root/GROUP/part/"features.json")["failures"],bool)
    record=test(values,truth,fixed)
    base=np.broadcast_to(fixed,scores.shape)
    control=test(base,truth,fixed)
    for b in PRICES:
        print(part,b,allowance(fixed,b,1),record[b],control[b],flush=True)
    save_json(root/GROUP/part/"cost.json",{"selection":token,"estimate":record,"fixed":control})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+")
    args=p.parse_args()
    for part in args.parts:
        if part=="calibrate":
            train(args.root)
        else:
            inspect(args.root,part)
