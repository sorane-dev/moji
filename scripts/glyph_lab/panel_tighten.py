"""Select a high-resolution objective on the same-font validation cohort only."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import torch
from comparison import read
from geometry_fit import invalid
from joint_fit import solver
from master_fit import OPTIONS,STEPS,WEIGHTS,tighten
from master_score import evaluate
from metrics import save_json
from panels_data import collection
from panels_fit import SIZES
from prepare import digest
from scale_data import teach
from single_precision import render
from canvas_fit import grade

GROUP="master"
BASE="adaptive-12-staged0.003"


def parent(root,part,order):
    base=root/"panels"/part/BASE
    file=base/"report.json"
    data=read(file)
    trial=base/"proposal.json"
    vectors=base/"paths.json.gz"
    if (digest(trial)!=data["proposal"] or read(trial)["vectors"]!=digest(vectors)
        or data["config"]["order"]!=order or data["config"]["budget"]!=12
        or data["config"]["policy"]!="adaptive" or digest(base/"local.otf")!=data["font"]):
        raise ValueError("unverified master start")
    with gzip.open(vectors,"rt") as f:
        return json.load(f),data,digest(file)


def scoring(batch,teacher,folder,order,obs,baseline):
    path=folder/"local.otf"
    ink,nbytes,clip=render(batch,"mj",SIZES,out=path)
    flags,scores=grade(obs,ink,clip)
    previous=np.asarray([[(i in baseline["failures"][str(s)]) for s in SIZES]
                         for i in range(len(teacher.ids))])
    if np.any((flags>0)&~previous):
        raise ValueError("a known structure regressed")
    from polish import likeness
    metrics=dict(n=len(teacher.ids),all=int(np.count_nonzero(~flags.any(1))),
                 native=float(likeness(obs[512],ink[512]).mean()),
                 average=float(scores.mean()),invalid=len(invalid(batch)),bytes=nbytes)
    metrics.update(evaluate(teacher,path,folder/"curve",order))
    return metrics


def run(root,part,name,*,rounds=STEPS):
    teacher,order=collection(root,part)
    batch,baseline,token=parent(root,part,order)
    obs={s:teach(teacher,s) for s in SIZES}
    folder=root/GROUP/part/f"{name}-{rounds}"
    folder.mkdir(parents=True,exist_ok=True)
    configuration={"base":token,"order":order,"weights":{str(k):v for k,v in WEIGHTS.items()},
                  "mode":name,"steps":rounds,"option":json.loads(json.dumps(OPTIONS[name])),
                  "solver":digest(solver())}
    file=folder/"paths.json.gz"
    trial=folder/"chosen.json"
    if not file.exists():
        batch,codes=tighten(batch,obs,name,rounds=rounds)
        with gzip.open(file,"wt",compresslevel=2) as f:
            json.dump(batch,f)
        save_json(trial,{"config":configuration,"vectors":digest(file),"codes":codes.tolist()})
    doc=read(trial)
    if doc["config"]!=configuration or doc["vectors"]!=digest(file):
        raise ValueError("master trial changed")
    with gzip.open(file,"rt") as f:
        batch=json.load(f)
    result=scoring(batch,teacher,folder,order,obs,baseline)
    save_json(folder/"audit.json",{"summary":result,"chosen":digest(trial),
             "font":digest(folder/"local.otf"),"curve":digest(folder/"curve/curve.json")})
    print(part,name,result,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("validation","independent","reserve","gj"))
    p.add_argument("name",choices=OPTIONS)
    p.add_argument("--rounds",type=int,default=STEPS)
    a=p.parse_args()
    torch.set_num_threads(1)
    run(a.root,a.part,a.name,rounds=a.rounds)
