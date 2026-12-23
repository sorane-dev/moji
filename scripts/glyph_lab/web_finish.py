"""Compose the browser fit with selective ring replacement and endpoint checks."""
import argparse
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import grade,images,measure
from comparison import read
from continuum_data import cohort
from joint_fit import take
from metrics import save_json
from outline_cleanup import review,valid
from preflight import pack
from prepare import digest
from pulse_study import LABEL as PARENT,policy
from ring_repair import LOSS,MAX_VARIANTS,rescue
from ring_study import FIRST,choose
from scale_collect import PANELS
from screen_study import read_path

LABEL="tuned16"
STEPS=2048


def settings(root,*,create=False):
    path=root/LABEL/"selection.json"
    setup={"first":digest(root/FIRST/"selection.json"),"source":PARENT,"parent":policy(root),
           "steps":STEPS,"variants":MAX_VARIANTS,"limit":LOSS,"winner":LABEL}
    if create and not path.exists():
        path.parent.mkdir(exist_ok=True)
        save_json(path,setup)
    if read(path)!=setup:
        raise ValueError("invalid postprocess settings")
    return setup,digest(path)


def marks(batch,steps=STEPS):
    indices=set()
    for focus in (False,True):
        results=review(batch,steps,cubic=True,focus=focus)
        indices.update(i for i,v in enumerate(results) if not valid(v))
    return sorted(indices)


def subset(batch,which):
    return pack([batch["paths"][i] for i in which])


def adjust(early,trial,obs,web):
    n=len(early["paths"])
    if n!=len(trial["paths"]) or len(obs[512])!=n:
        raise ValueError("wrong number of glyphs")
    flags,_=grade(web,*measure(trial))
    missed=np.flatnonzero(flags.any(1))
    result=trial["paths"].copy()
    changes={}
    if len(missed):
        pos,alternates=choose(subset(early,missed),take(obs,missed),take(web,missed))
        for k,candidate in zip(pos,alternates,strict=True):
            if candidate:
                i=int(missed[k])
                result[i]=candidate["path"]
                changes[i]="browser-"+candidate["kind"]
    final=pack(result)
    problems=marks(final)
    print("endpoint review",len(problems),len(changes),flush=True)
    if problems:
        repairs=rescue(subset(final,problems),take(obs,problems),take(web,problems),preserve=True,steps=STEPS)
        for i,candidate in zip(problems,repairs,strict=True):
            if not candidate:
                raise ValueError(f"no safe repair for position {i}")
            result[i]=candidate["path"]
            changes[i]=changes.get(i,"")+" endpoint-"+candidate["kind"]
    return pack(result),changes


def infer(root,early,obs,web):
    from pulse_study import infer as optimize
    from solid_study import apply
    settings(root)
    base,_=apply(root,"webcut16",early,obs)
    trial,_=optimize(root,base,obs,web)
    final,edits=adjust(early,trial,obs,web)
    return final,[32000 if j in edits else 0 for j in range(len(final["paths"]))]


def run(root,part):
    cfg,token=settings(root,create=True)
    rows,teacher,order=cohort(root,part)
    early=read_path(root/FIRST/part,FIRST,order,cfg["first"])
    parent=read_path(root/PARENT/part,PARENT,order,cfg["parent"])
    web,overflow=images(teacher,part)
    if any(overflow.values()):
        raise ValueError("cropped observation")
    obs=acquire(teacher,{s:np.arange(len(rows)) for s in PANELS})
    final,edits=adjust(early,parent,obs,web)
    codes=[32000 if j in edits else 0 for j in range(len(rows))]
    folder=root/LABEL/part
    folder.mkdir(exist_ok=True)
    save_json(folder/"changes.json",{"edits":edits,"parent":digest(root/PARENT/part/f"{PARENT}.json")})
    export(root,part,LABEL,PARENT,token,(rows,teacher,order),parent,final,obs,web,codes,digest(folder/"changes.json"))


def export(root,part,label,parent,token,inputs,start,result,obs,web,codes,source):
    from continuum_data import EXTERNAL
    from cross_size import more_sizes
    from dense_study import DENSE
    from highres import ACGJM,IPAMJ
    from native_study import analyze
    from quality import compare
    rows,teacher,order=inputs
    folder=root/label/part
    folder.mkdir(parents=True,exist_ok=True)
    before,_=grade(web,*measure(start))
    ink,extra=measure(result)
    after,_=grade(web,ink,extra)
    if (after>before).any():
        raise ValueError("browser structure regression")
    report=compare(web,ink,extra,teacher.ids)
    save_json(folder/"browser.json",report)
    print(label,report["passed"],"lost",int((after>=8).any(1).sum()),flush=True)
    summary=analyze(folder,label,ACGJM if part.endswith("gj") else IPAMJ,rows,teacher,order,obs,
                    result,{"correction":codes,"source":source},token,grid=DENSE)
    prior=read(root/parent/part/f"{parent}-summary.json")
    if summary["display_failures"] or not set(summary["acquisition_misses"])<=set(prior["acquisition_misses"]):
        raise ValueError("unexpected native regression")
    other=more_sizes(teacher,folder/f"{label}.otf",teacher.ids,EXTERNAL)
    save_json(folder/f"{label}-external.json",other)
    print(label,"external",other["passed"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("gj","cal_test","view_gj"))
    a=p.parse_args()
    run(a.root,a.part)
