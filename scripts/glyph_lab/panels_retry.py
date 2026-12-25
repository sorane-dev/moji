"""Resolve remaining conflicts against measured masks and frozen unobserved proxies."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive import ranking,ranking_csv
from comparison import read
from joint_fit import take
from metrics import save_json
from optical_text import improve
from panels_data import GROUP,PARTS,load,LEVELS
from panels_export import requests,collect,audit,allocate_requests
from panels_fit import targets,SIZES,grade_batch,schedule
from preflight import pack
from prepare import digest
from scale_collect import LIMIT
from single_precision import render

RECIPES=((1.,.06,.2,.08),(4.,.15,.12,.22),(0.,.06,.15,.31),(8.,.4,.08,.26),
         (1.25,.08,1.,.42),(2.,.01,.08,.16))


def restore(start,partial,measured,*,limit=LIMIT,verbose=False):
    initial,_,_=render(pack([start]),"mj",SIZES)
    ref,visible=targets([measured],initial)
    def score(p):
        ink,_,bounds=render(pack([p]),"mj",SIZES)
        flags,a,b,c=grade_batch(ref,ink,bounds,visible)
        return int(a[0]),int(b[0]),float(c[0]),[s for s,bad in zip(SIZES,flags[0],strict=True) if bad]
    base=score(start)
    state=score(partial)
    if not state[0] and not state[1]:
        return partial,state,None
    winner=partial
    decision=None
    fallback=None
    for j,(span,weight,smooth,step) in enumerate(RECIPES):
        info,p=improve(winner,ref,span=span,coefficient=weight,smooth=smooth,limit=step,rounds=15)
        trial=score(p)
        if verbose:
            print("step",j,trial[:2],round(base[2]-trial[2],6),trial[-1],flush=True)
        # Keep the tight budget on the primary search trajectory. A wider
        # budget may rescue an otherwise unresolved case, at minimum ink loss.
        if (not trial[0] and not trial[1] and trial[2]>=base[2]-limit
                and (fallback is None or trial[2]>fallback[1][2])):
            fallback=p,trial,j
        if (trial[2]>=base[2]-min(limit,LIMIT) and
            (trial[0],trial[1],-trial[2]) < (state[0],state[1],-state[2])):
            winner,state,decision=p,trial,j
        if not state[0] and not state[1]:
            break
    if (state[0] or state[1]) and fallback is not None:
        return fallback
    return winner,state,decision


def revise(start,partial,codes,measured,*,limit=LIMIT,verbose=False):
    n=len(start["paths"])
    if len(measured)!=n or len(partial["paths"])!=n or codes.shape!=(n,3):
        raise ValueError("misaligned fallback set")
    changed=codes.copy()
    paths=partial["paths"].copy()
    events={}
    for i in np.flatnonzero(codes[:,1:].any(1)).tolist():
        p,state,choice=restore(start["paths"][i],paths[i],measured[i],limit=limit,verbose=verbose)
        if choice is not None:
            paths[i]=p
            changed[i]=[31+choice,*state[:2]]
        events[i]={"choice":choice,"status":list(state)}
        print("retry",i,choice,state[0],state[1],state[-1],flush=True)
    return pack(paths),changed,events


def run(root,part,scheme,budget,*,limit=LIMIT,verbose=False):
    teacher,order,batch,_=load(root,part)
    scores,token=requests(root,part,scheme)
    ranks,n=allocate_requests(root,scores,scheme,budget)
    base=root/GROUP/part/f"{scheme}-{budget:g}"
    folder=base.parent/f"{scheme}-{budget:g}-staged{limit:g}"
    folder.mkdir(exist_ok=True)
    mark=base/"proposal.json"
    doc=read(mark)
    previous=doc["config"]
    vectors=base/"paths.json.gz"
    plan=folder/"requests.csv"
    ranking_csv(plan,teacher.ids,ranks,scores,n,levels=LEVELS)
    if (token!=previous["selection"] or order!=previous["order"] or previous["plan"]!=digest(plan)
        or doc["vectors"]!=digest(vectors) or previous["input"]!=digest(base.parent/"seed.json")):
        raise ValueError("changed adaptive input")
    data=collect(teacher,schedule(ranks,n))
    config=dict(previous,parent=digest(mark),first=LIMIT,limit=limit,recipes=[list(v) for v in RECIPES])
    if not (folder/"proposal.json").exists():
        with gzip.open(vectors,"rt") as f:
            partial=json.load(f)
        result,codes,events=revise(batch,partial,np.asarray(doc["codes"]),data,limit=limit,verbose=verbose)
        path=folder/"paths.json.gz"
        with gzip.open(path,"wt",compresslevel=1) as f:
            json.dump(result,f)
        save_json(folder/"proposal.json",{"config":config,"codes":codes.tolist(),"events":events,"vectors":digest(path)})
    audit(teacher,folder,data,config)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=PARTS)
    p.add_argument("scheme",choices=("adaptive","fixed","pixels"))
    p.add_argument("budget",type=float)
    p.add_argument("--limit",type=float,default=LIMIT)
    p.add_argument("--verbose",action="store_true")
    a=p.parse_args()
    run(a.root,a.part,a.scheme,a.budget,limit=a.limit,verbose=a.verbose)
