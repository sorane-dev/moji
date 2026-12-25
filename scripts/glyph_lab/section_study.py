"""Stress-test preserving dense screens during local contour subdivision."""
import argparse
import gzip
from functools import partial
import json
from pathlib import Path

import numpy as np

from adaptive_study import acquire
from canvas_fit import images,measure,grade
from canvas_sections import MODES,proposals,SEED,SAMPLES,SPANS
from comparison import read
from continuum_data import SAMPLE,cohort
from knot_fit import LABEL as PRIOR,GROUP as PARENT,choose,seek
from knot_study import plan as parent
from metrics import save_json
from prepare import digest
from preflight import pack
from scale_collect import PANELS
from screen_study import read_path

GROUP="sections"
LABEL="sections16"


def controls(root,part):
    base=root/PARENT/part
    rows,teacher,order=cohort(root,part)
    previous=read_path(base,PRIOR,order,None if part==SAMPLE else parent(root))
    source=read(base/"browser.json")
    if [r["id"] for r in source["rows"]]!=teacher.ids:
        raise ValueError("invalid order")
    # Re-render the starting state rather than filtering by teacher identity.
    web,clip=images(teacher,part)
    if any(clip.values()):
        raise ValueError("reference cropped")
    flags,quality=grade(web,*measure(previous))
    rejected=np.flatnonzero(flags.any(axis=1))
    if len(rows)-len(rejected)!=source["passed"]:
        raise ValueError("measured count changed")
    obs=acquire(teacher,{s:rejected for s in PANELS})
    begin=pack([previous["paths"][i] for i in rejected])
    setup={"part":part,"parent":digest(base/f"{PRIOR}-moves.json"),"initial":digest(base/"browser.json"),
        "order":order,"seed":SEED,"samples":SAMPLES,"spans":list(SPANS),"schema":1}
    return begin,obs,{s:x[rejected] for s,x in web.items()},rejected,setup


def run(root,part,mode,rounds):
    folder=root/GROUP/part/f"{mode}{rounds}"
    folder.mkdir(parents=True,exist_ok=False)
    begin,obs,web,ids,setup=controls(root,part)
    print("start",part,mode,len(ids),flush=True)
    data=seek(begin,obs,web,rounds=rounds,propose=partial(proposals,mode=mode))
    path=folder/"moves.json.gz"
    with gzip.open(path,"wt") as f:
        json.dump(data,f,separators=(",",":"))
    chosen,flags,steps=choose(begin,data)
    measured,_=grade(web,*measure(chosen))
    if not np.array_equal(measured,flags):
        raise ValueError("failed browser verification")
    doc={"config":setup,"rounds":rounds,"mode":mode,"cases":digest(path),"ids":ids.tolist(),
         "improved":int((steps>0).sum()),"recovered":int((~flags.any(1)).sum()),"price":int(flags.sum())}
    save_json(folder/"summary.json",doc)
    print("section",part,mode,len(ids),doc["improved"],doc["recovered"],doc["price"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=(SAMPLE,"view_gj","cal_test","gj"))
    p.add_argument("mode",choices=MODES)
    p.add_argument("--rounds",type=int,default=4)
    a=p.parse_args()
    run(a.root,a.part,a.mode,a.rounds)
