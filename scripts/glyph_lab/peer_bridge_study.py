"""Fit the ranking on calibration masters, then compare true OTF output."""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive import ranking
from comparison import read
from confidence import IMPORTANCE
from fusion_study import schedule
from large_input import QUERY
from metrics import save_json
from peer_bridge import GROUP,FACTORS,FLOORS,Inspector,policy,predict,schedule as priorities
from peer_guard_study import assess
from peer_request import LEVELS
from peer_request_study import prepare
from quality import compare
from scale_data import teach
from single_precision import render


def calibrate(root):
    inspector=Inspector()
    teacher,_,_,batch,_,scores=prepare(root,"validation",inspector)
    evidence=inspector.all(scores,root)
    images,_,outside=render(batch,"mj",QUERY)
    observed=compare({s:teach(teacher,s) for s in QUERY},images,outside,teacher.ids)
    truth=np.array([[[bool(r[str(s)]["changed"] or r[str(s)]["overflow"]),bool(r[str(s)]["lost"])]
             for s in QUERY] for r in observed["rows"]])
    cases=[]
    for factor in FACTORS:
        for floor in FLOORS:
            order=ranking(priorities(evidence,factor,floor))
            history=[]
            loss=0.
            for budget in LEVELS:
                remain=order>=round(budget*len(truth))
                failed,lost=[int((remain&truth[:,:,k]).any(1).sum()) for k in (0,1)]
                history.append([len(truth)-failed,lost])
                loss+=(failed+IMPORTANCE*lost)*(1+3*budget**2)
            cases.append({"factor":factor,"floor":floor,"history":history,"loss":loss})
            print(factor,floor,round(loss,3),history,flush=True)
    print(policy(root,create=cases),flush=True)


def study(root,part,budgets):
    start=monotonic()
    dest=root/GROUP/part
    dest.mkdir(exist_ok=True)
    _,token=policy(root)
    inspector=Inspector()
    teacher,order,raw,batch,goals,scores=prepare(root,part,inspector)
    features=inspector.all(scores,root)
    adjusted=predict(root,features)
    ranks=ranking(adjusted)
    plan={"order":order,"selection":token,"rank":ranks.tolist(),"scores":adjusted.tolist(),
          "components":features.tolist()}
    p=dest/"requests.json"
    if p.exists() and read(p)!=plan:
        raise ValueError("request order changed")
    save_json(p,plan)
    print(part,"n",len(raw),"bridge",(features[:,:,1]>0).sum(0),"ranked",round(monotonic()-start,2),flush=True)
    plans={f"q{q:03d}":schedule(ranks,round(len(raw)*q/100)) for q in budgets}
    if part in ("challenge","reserve","sealed"):
        plans["fixed24"]={s:np.arange(len(raw) if s==24 else 0) for s in QUERY}
    assess(dest,plans,order,token,teacher,raw,batch,goals,start,part)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("select","independent","audit","challenge","gj","reserve","sealed"))
    p.add_argument("--budgets",nargs="+",type=int,default=(100,125,150,50,25))
    args=p.parse_args()
    torch.set_num_threads(1)
    if args.part=="select":
        calibrate(args.root)
    else:
        study(args.root,args.part,args.budgets)
