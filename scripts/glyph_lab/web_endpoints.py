"""Check both dense samplings before signing off a combined web edition."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import images
from comparison import read
from continuum_data import cohort
from joint_fit import take
from metrics import save_json
from outline_cleanup import review,valid
from preflight import pack
from prepare import digest
from ring_repair import rescue
from scale_collect import PANELS

LABEL="webcut16"
STEPS=2048


def changed(batch):
    return [i for i,r in enumerate(review(batch,STEPS,cubic=True,focus=True)) if not valid(r)]


def restore(batch,idx,obs,web):
    if not len(idx):
        return {},[]
    initial=pack([batch["paths"][i] for i in idx])
    choices=rescue(initial,obs,web,preserve=True)
    result={k:p["path"] for k,p in zip(idx,choices,strict=True) if p}
    return result,[i for i in idx if i not in result]


def run(root):
    folder=root/LABEL/"gj"
    record=read(folder/f"{LABEL}.json")
    vectors=folder/f"{LABEL}.json.gz"
    with gzip.open(vectors,"rt") as f:
        start=json.load(f)
    observations=root/f"health/{LABEL}-{STEPS}-cubic-ends.json"
    report=read(observations)
    _,teacher,order=cohort(root,"gj")
    if (record["ordering"]!=order or record["paths"]!=digest(vectors)
        or report["config"]["font"]!=record["font"]
        or [r["id"] for r in report["rows"]]!=teacher.ids):
        raise ValueError("changed browser master")
    idx=[i for i,row in enumerate(report["rows"]) if not valid(row)]
    web,clip=images(teacher,"gj")
    if any(clip.values()):
        raise ValueError("cropped measurement")
    obs=acquire(teacher,{s:np.asarray(idx) for s in PANELS})
    result,outstanding=restore(start,idx,obs,take(web,idx))
    save_json(folder/"focus.json",{"health":digest(observations),"source":digest(vectors),
        "positions":idx,"edits":result,"residual":outstanding})
    print("corrected",len(result),"remaining",outstanding,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    run(p.parse_args().root)
