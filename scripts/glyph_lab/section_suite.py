"""Recompile a complete browser-aware font from recorded subdivision trials."""
import argparse
from functools import partial
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import SIZES, grade, images, measure
from canvas_sections import SEED, SAMPLES, SPANS, proposals
from canvas_study import UNSEEN
from comparison import read
from continuum_data import EXTERNAL, SAMPLE, cohort
from cross_size import more_sizes
from dense_study import DENSE
from highres import ACGJM, IPAMJ
from joint_fit import take
from knot_fit import choose, seek
from knot_study import plan as parent
from metrics import save_json
from native_study import analyze
from prepare import digest
from preflight import pack
from quality import compare
from scale_collect import PANELS
from screen_study import read_path
from section_study import GROUP, LABEL, PARENT, PRIOR, controls

MODE="both"
ROUNDS=9


def config(root):
    return {"parent":parent(root),"seed":SEED,"samples":SAMPLES,"spans":list(SPANS),
            "mode":MODE,"rounds":ROUNDS,"measurements":list(PANELS),"browser":list(SIZES)}


def plan(root):
    src=root/GROUP/"selection.json"
    doc=read(src)
    if (doc["config"]!=config(root) or doc["winner"]!=LABEL or
        doc["after"]<=doc["before"] or not doc["verified"]):
        raise ValueError("missing pilot result for browser correction")
    return digest(src)


def insert(batch,ids,changed,steps):
    paths=list(batch["paths"])
    codes=[0]*len(paths)
    for i,p,step in zip(ids,changed["paths"],steps,strict=True):
        paths[i]=p
        codes[i]=int(26000+step) if step else 0
    return pack(paths),codes


def infer(root,batch,obs,web):
    plan(root)
    flags,_=grade(web,*measure(batch))
    idx=np.flatnonzero(flags.any(axis=1))
    if not len(idx):
        return batch,[0]*len(batch["paths"])
    start=pack([batch["paths"][i] for i in idx])
    data=seek(start,take(obs,idx),take(web,idx),rounds=ROUNDS,
              propose=partial(proposals,mode=MODE))
    result,_,steps=choose(start,data)
    return insert(batch,idx,result,steps)


def run(root,part):
    dest=root/GROUP/part
    src=dest/f"{MODE}{ROUNDS}"
    doc=read(src/"summary.json")
    pilot=part==SAMPLE
    token=None if pilot else plan(root)
    subset,_,_,idx,setup=controls(root,part)
    source=src/"moves.json.gz"
    if (doc["config"]!=setup or doc["ids"]!=idx.tolist() or doc["mode"]!=MODE
        or doc["rounds"]!=ROUNDS or doc["cases"]!=digest(source)):
        raise ValueError("outdated local trials")
    with gzip.open(source,"rt") as f:
        cases=json.load(f)
    subset,observed,steps=choose(subset,cases)
    rows,teacher,order=cohort(root,part)
    original=root/PARENT/part
    batch=read_path(original,PRIOR,order,None if pilot else parent(root))
    final,codes=insert(batch,idx,subset,steps)
    obs=acquire(teacher,{s:np.arange(len(rows)) for s in PANELS})
    web,over=images(teacher,part)
    ink,clip=measure(final)
    audit=compare(web,ink,clip,teacher.ids)
    before=read(original/"browser.json")
    if (any(over.values()) or not np.array_equal(grade(web,ink,clip)[0][idx],observed)
        or audit["passed"]!=before["passed"]+doc["recovered"]
        or any(a["pass"] and not b["pass"] for a,b in zip(before["rows"],audit["rows"],strict=True))):
        raise ValueError("browser regression")
    save_json(dest/"browser.json",audit)
    record={"correction":codes,"choices":digest(source)}
    check=analyze(dest,LABEL,ACGJM if part.endswith("gj") else IPAMJ,rows,teacher,order,obs,
                  final,record,token,grid=DENSE,sample=pilot)
    if (not set(check["acquisition_misses"])<=set(read(original/f"{PRIOR}-summary.json")["acquisition_misses"])
        or check.get("display_failures")):
        raise ValueError("lost native measurements")
    if pilot:
        save_json(root/GROUP/"selection.json",{"winner":LABEL,"config":config(root),"before":before["passed"],
                "after":audit["passed"],"verified":True,"canvas_inputs":list(SIZES)})
    extra=more_sizes(teacher,dest/f"{LABEL}.otf",teacher.ids,EXTERNAL)
    save_json(dest/f"{LABEL}-external.json",extra)
    unseen=compare(images(teacher,part,UNSEEN)[0],*measure(final,UNSEEN),teacher.ids)
    save_json(dest/"browser-other.json",{"report":unseen,"sizes":list(UNSEEN)})
    print(part,before["passed"],audit["passed"],"external",extra["passed"],"other",unseen["passed"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=(SAMPLE,"view_gj","cal_test","gj"))
    a=p.parse_args()
    run(a.root,a.part)
