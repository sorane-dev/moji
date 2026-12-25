"""Try alternative intersection repairs only where the prior browser check passed."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from canvas_fit import grade,measure
from comparison import read
from joint_fit import take
from knot_fit import native
from metrics import save_json
from preflight import pack
from prepare import digest
from ring_repair import LOSS,MAX_VARIANTS,rescue
from web_sites import load

FIRST="refit16"
BASE="webcut16"
GROUP="retouch"


def choose(batch,obs,web):
    flags,_=grade(web,*measure(batch))
    eligible=np.flatnonzero(~flags.any(1))
    if len(eligible):
        ft,_=native([batch["paths"][i] for i in eligible],obs,eligible)
        eligible=eligible[ft==0]
    if not len(eligible):
        return [],[]
    short=pack([batch["paths"][i] for i in eligible])
    return eligible.tolist(),rescue(short,take(obs,eligible),take(web,eligible))


def study(root,part):
    _,obs,web,cfg=load(root,BASE,part)
    folder=root/GROUP/part
    folder.mkdir(parents=True,exist_ok=True)
    src=root/FIRST/part
    file=src/f"{FIRST}.json.gz"
    doc=read(src/f"{FIRST}.json")
    if cfg["order"]!=doc["ordering"] or digest(file)!=doc["paths"]:
        raise ValueError("incorrect initial outline")
    with gzip.open(file,"rt") as f:
        previous=json.load(f)
    subset=pack([previous["paths"][i] for i in cfg["positions"]])
    eligible,answers=choose(subset,obs,web)
    cases=folder/"corrections.json.gz"
    with gzip.open(cases,"wt") as f:
        json.dump(answers,f,separators=(",",":"))
    report={"config":cfg,"before":digest(file),"choices":digest(cases),
        "ids":[cfg["positions"][i] for i in eligible],"budget":LOSS,"limit":MAX_VARIANTS,
        "fixed":sum(bool(p) for p in answers)}
    save_json(folder/"summary.json",report)
    print(part,len(eligible),report["fixed"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part")
    a=p.parse_args()
    study(a.root,a.part)
