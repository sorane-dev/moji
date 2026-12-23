"""Paired counts and uncertainty from complete exported axes.

Group bootstrap by primary radical. CIs describe sampling variability across
groups, not training seeds or robustness across type designs.
"""
import argparse
from pathlib import Path
import numpy as np
from comparison import read
from metrics import save_json
from motion_data import FOLDER
from prepare import digest

SEED=320411
DRAWS=10000


def samples(radicals,values):
    cats,ids=np.unique(radicals,return_inverse=True)
    sizes=np.bincount(ids)
    n=len(cats)
    if n<2:
        raise ValueError("insufficient radical groups")
    rng=np.random.default_rng(SEED)
    groups=rng.integers(n,size=(DRAWS,n))
    totals=np.bincount(ids,weights=values)
    subset=totals[groups].sum(1)/sizes[groups].sum(1)
    return dict(groups=n,difference=float(np.mean(values)),low=float(np.quantile(subset,.025)),
                high=float(np.quantile(subset,.975)),positive=int((totals>0).sum()))


def result(items,a,b,size="128"):
    if [x["id"] for x in items]!=[q["id"] for q in a] or [x["id"] for x in items]!=[q["id"] for q in b]:
        raise ValueError("unpaired character order")
    if len(set(x["id"] for x in items))!=len(items):
        raise ValueError("duplicate character")
    r=[x["radical"] for x in items]
    x,y=[np.array([q[size]["iou"] for q in group]) for group in (a,b)]
    p,q=[np.array([v["pass"] for v in group],bool) for group in (a,b)]
    return dict(n=len(items),size=int(size),before=float(x.mean()),after=float(y.mean()),
                ci=samples(r,y-x),higher=int((y>x).sum()),lower=int((y<x).sum()),
                previous=int(p.sum()),passed=int(q.sum()),gain=int((~p&q).sum()),
                loss=int((p&~q).sum()),strict_ci=samples(r,q.astype(float)-p))


def load(folder,weight):
    trial=read(folder/"trial.json")
    doc=read(folder/f"w{weight}.json")
    if doc["font"]!=trial["data"]["output"] or digest(folder/"axis.otf")!=doc["font"]:
        raise ValueError("unverified exported font")
    return trial,doc


def rows(root,part):
    if part=="reserve":
        src=root/"noto/interpolation/selection.json"
    elif part in ("test","validation"):
        src=root/f"noto/{part}/manifest.json"
    else:
        src=root/FOLDER/"sets"/part/"selection.json"
    return read(src)["rows"]


def run(root,part,control,model):
    folder=root/FOLDER/"bench"/part
    cohort=rows(root,part)
    if {q["radical"] for q in cohort}&{s["radical"] for s in read(root/"noto/train/manifest.json")["rows"]}:
        raise ValueError("shared training radical")
    report={}
    for path in sorted((folder/model).glob("w[0-9][0-9][0-9].json")):
        key=path.stem[1:]
        (a,v),(b,w)=(load(folder/n,key) for n in (control,model))
        if (a["data"]["font"]!=b["data"]["font"] or v["target"]!=w["target"] or
            v["reference_overflow"]!=w["reference_overflow"]):
            raise ValueError("different sources or targets")
        data=result(cohort,v["result"]["rows"],w["result"]["rows"])
        data["files"]=[v["font"],w["font"]]
        report[key]=data
        print(part,key,data["higher"],data["lower"],"pass",data["previous"],data["passed"],
              "gain",data["gain"],"loss",data["loss"],
              "pp",*(round(data["ci"][k]*100,3) for k in ("difference","low","high")),flush=True)
    if not report:
        raise ValueError("no reports")
    save_json(folder/f"{control}-vs-{model}.json",dict(seed=SEED,draws=DRAWS,
        control=control,model=model,by_weight=report))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part")
    p.add_argument("control")
    p.add_argument("model")
    args=p.parse_args()
    run(args.root,args.part,args.control,args.model)
