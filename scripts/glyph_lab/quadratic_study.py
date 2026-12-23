"""Render paired exports on a predetermined diagnostic cohort."""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive_study import acquire
from browser_audit import draw
from canvas_fit import SIZES,chrome,images,raw_font
from canvas_study import UNSEEN
from continuum_data import EXTERNAL,SAMPLE,cohort
from knot_fit import GROUP,LABEL
from knot_study import plan
from metrics import save_json
from prepare import digest
from quality import compare
from quadratic import convert,images as native
from scale_collect import PANELS
from screen_study import read_path

MODES=((2048,.25),(2048,1.),(4096,.5),(8192,.5),(16384,.25),(16384,.0625),(16384,.015625))


def paired(ref,actual,clip,ids,sizes):
    audit=compare({s:ref[s] for s in sizes},{s:actual[s] for s in sizes},
                  {s:clip[s] for s in sizes},ids)
    return {"passed":audit["passed"],"sizes":audit["sizes"]}


def run(root,part):
    start=monotonic()
    rows,teacher,order=cohort(root,part)
    src=root/GROUP/part
    batch=read_path(src,LABEL,order,None if part==SAMPLE else plan(root))
    cff=raw_font(batch)
    n=len(rows)
    obs=acquire(teacher,{s:np.arange(n) for s in (*PANELS,*EXTERNAL)})
    web,clip=images(teacher,part,(*SIZES,*UNSEEN))
    if any(clip.values()):
        raise ValueError("cropped canvas reference")
    folder=root/"quadratic"/part
    folder.mkdir(parents=True,exist_ok=True)
    results={}
    for grid,tol in [(None,None),*MODES]:
        name=f"tt-{grid}-{tol}" if grid else "cff"
        data=convert(cff,grid,tol) if grid else cff
        raster,over=native(data,n,tuple(obs))
        canvas,outside=draw(data,n,tuple(web),chrome())
        item={"bytes":len(data)}
        for title,target,ink,bounds,sizes in (
            ("native",obs,raster,over,PANELS),("extra",obs,raster,over,EXTERNAL),
            ("chrome",web,canvas,outside,SIZES),("other",web,canvas,outside,UNSEEN)):
            item[title]=paired(target,ink,bounds,teacher.ids,sizes)
        results[name]=item
        print(part,name,n,[item[k]["passed"] for k in ("native","extra","chrome","other")],
              round(item["native"]["sizes"]["512"]["iou"],6),len(data),round(monotonic()-start,1),flush=True)
        save_json(folder/"results.json",{"source":digest(src/f"{LABEL}.json.gz"),
            "order":order,"n":n,"scores":results})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=(SAMPLE,"cal_test","view_gj","gj"))
    a=p.parse_args()
    run(a.root,a.part)
