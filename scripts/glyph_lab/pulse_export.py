"""Build a conventional CFF and measure every view again after local corrections."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import grade,images,measure
from comparison import read
from continuum_data import EXTERNAL,cohort
from cross_size import more_sizes
from dense_study import DENSE
from highres import ACGJM, IPAMJ
from metrics import save_json
from native_study import analyze
from prepare import digest
from pulse_study import LABEL,PARENT,compose,policy
from quality import compare
from scale_collect import PANELS
from screen_study import read_path


def finish(root,part):
    token=policy(root)
    folder=root/LABEL/part
    src=root/PARENT/part
    previous=read(src/f"{PARENT}-summary.json")
    rows,teacher,order=cohort(root,part)
    master=read_path(src,PARENT,order,read(folder.parent/"selection.json")["parent"])
    cfg=read(folder/"cases.json")["config"]
    meta=read(folder/"edits.json")
    file=folder/"edits.json.gz"
    if (cfg["selection"]!=token or cfg["order"]!=order or cfg["part"]!=part
        or cfg["source"]!=digest(src/f"{PARENT}.json") or meta["cases"]!=digest(folder/"cases.json")
        or meta["trial"]!=digest(file)):
        raise ValueError("stale candidate")
    with gzip.open(file,"rt") as f:
        edits=json.load(f)
    result,codes=compose(master,cfg["positions"],edits,meta["steps"])
    web,over=images(teacher,part)
    obs=acquire(teacher,{s:np.arange(len(rows)) for s in PANELS})
    before,_=grade(web,*measure(master))
    ink,overflow=measure(result)
    after,_=grade(web,ink,overflow)
    if (any(over.values()) or (after>before).any() or
        np.flatnonzero(before.any(1)).tolist()!=cfg["positions"]
        or before[cfg["positions"]].tolist()!=cfg["web"]):
        raise ValueError("web regression or missing inputs")
    browser=compare(web,ink,overflow,teacher.ids)
    save_json(folder/"browser.json",browser)
    print("canvas",part,len(rows),browser["passed"],"lost",int((after>=8).any(1).sum()),flush=True)
    records={"correction":codes,"source":digest(folder/"edits.json")}
    summary=analyze(folder,LABEL,ACGJM if part.endswith("gj") else IPAMJ,rows,teacher,order,obs,
                    result,records,token,grid=DENSE)
    if (summary["display_failures"] or
        not set(summary["acquisition_misses"])<=set(previous["acquisition_misses"])):
        raise ValueError("native regression")
    extra=more_sizes(teacher,folder/f"{LABEL}.otf",teacher.ids,EXTERNAL)
    save_json(folder/f"{LABEL}-external.json",extra)
    print("verified",part,extra["passed"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part")
    a=p.parse_args()
    finish(a.root,a.part)
