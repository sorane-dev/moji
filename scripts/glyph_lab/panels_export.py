"""Acquire a strict per-cohort budget, then audit an actual complete 13-grid font."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive import ranking,ranking_csv
from adaptive_study import acquire
from comparison import read
from metrics import save_json
from panels_data import GROUP,PARTS,LEVELS,load
from panels_fit import SIZES,schedule,fit
from panels_policy import file_data,policy,priorities
from prepare import digest
from quality import compare
from scale_data import teach
from single_precision import render


def requests(root,part,scheme):
    chosen,token=policy(root)
    table,old=file_data(root,part)
    scores=priorities(table,old,chosen)
    if scheme=="fixed":
        scores=np.broadcast_to(read(root/GROUP/"selection.json")["fixed"],scores.shape).copy()
    elif scheme=="pixels":
        from panels_budget import cost_policy,unit_price
        chosen,token=cost_policy(root)
        scores=unit_price(scores,chosen)
    elif scheme!="adaptive":
        raise ValueError("invalid acquisition method")
    return scores,token


def allocate_requests(root,scores,scheme,budget):
    if scheme=="pixels":
        from panels_budget import allocate,allowance
        fixed=read(root/GROUP/"selection.json")["fixed"]
        cost=allowance(fixed,budget,len(scores))
        return allocate(scores,cost)
    if scheme not in ("adaptive","fixed") or not 0<=budget<=len(LEVELS):
        raise ValueError("invalid request plan")
    return ranking(scores),round(budget*len(scores))


def collect(teacher,order):
    data=acquire(teacher,order)
    native=teach(teacher,512)
    measured=[{512:tile} for tile in native]
    for s,indices in order.items():
        for i,ink in zip(indices,data[s],strict=True):
            measured[i][s]=ink
    return measured


def audit(teacher,folder,measured,config):
    trial=folder/"paths.json.gz"
    doc=read(folder/"proposal.json")
    if doc["config"]!=config or doc["vectors"]!=digest(trial):
        raise ValueError("stale panel trial")
    with gzip.open(trial,"rt") as f:
        batch=json.load(f)
    codes=np.asarray(doc["codes"])
    font=folder/"local.otf"
    ink,amount,clip=render(batch,"mj",SIZES,out=font)
    # All additional labels are loaded only after the font has been written.
    counts=np.zeros(len(teacher.ids),int)
    observed=np.zeros_like(counts)
    dots=np.zeros_like(counts)
    rates={}
    masks={}
    for s in SIZES:
        a=teach(teacher,s)
        q=compare({s:a},{s:ink[s]},{s:clip[s]},teacher.ids)
        rates[s]=q["sizes"][str(s)]
        changed=np.array([not v["pass"] for v in q["rows"]])
        lost=np.array([v[str(s)]["lost"] for v in q["rows"]])
        supplied=np.array([s in inputs for inputs in measured])
        if any(not np.array_equal(a[i],measured[i][s]) for i in np.flatnonzero(supplied)):
            raise ValueError("observation replay mismatch")
        counts+=changed
        dots+=lost
        observed+=changed&supplied
        masks[s]=np.flatnonzero(changed).tolist()
    if not np.array_equal(observed>0,codes[:,1]>0):
        raise ValueError("incorrect count of observed failures")
    report={"n":len(counts),"all":int((counts==0).sum()),"observed":int((observed==0).sum()),
            "changed":int(counts.sum()),"lost":int((dots>0).sum()),"native":rates[512]["iou"],
            "input_revisions":int((codes[:,0]>0).sum()),"moved_unseen":int((codes[:,2]>0).sum()),
            "bytes":amount}
    save_json(folder/"report.json",{"config":config,"summary":report,"measurements":rates,
        "font":digest(font),"proposal":digest(folder/"proposal.json"),"failures":masks})
    print(config["part"],config["policy"],config["budget"],report,flush=True)


def run(root,part,scheme,budget):
    if budget<0 or budget>len(LEVELS):
        raise ValueError("invalid per-glyph supplemental budget")
    teacher,order,batch,_=load(root,part)
    scores,token=requests(root,part,scheme)
    ranks,n=allocate_requests(root,scores,scheme,budget)
    folder=root/GROUP/part/f"{scheme}-{budget:g}"
    folder.mkdir(exist_ok=True)
    plan=folder/"requests.csv"
    ranking_csv(plan,teacher.ids,ranks,scores,n,levels=LEVELS)
    which=schedule(ranks,n)
    measured=collect(teacher,which)
    counts=[len(which[s]) for s in LEVELS]
    config={"policy":scheme,"selection":token,"budget":budget,"additional":n,
        "counts":counts,"sizes":list(LEVELS),"part":part,"order":order,"plan":digest(plan),
        "pixels":int(sum(s*s*len(g) for s,g in which.items())),
        "input":digest(folder.parent/"seed.json"),"evidence":digest(folder.parent/"evidence.json")}
    print("requests",part,scheme,budget,n,counts,flush=True)
    file=folder/"paths.json.gz"
    if not (folder/"proposal.json").exists():
        result,decisions=fit(batch,measured)
        with gzip.open(file,"wt",compresslevel=1) as f:
            json.dump(result,f)
        save_json(folder/"proposal.json",{"config":config,"vectors":digest(file),"codes":decisions.tolist()})
    audit(teacher,folder,measured,config)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=PARTS)
    p.add_argument("scheme",choices=("adaptive","fixed","pixels"))
    p.add_argument("budgets",nargs="+",type=float)
    a=p.parse_args()
    for b in a.budgets:
        run(a.root,a.part,a.scheme,b)
