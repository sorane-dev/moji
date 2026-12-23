"""Verify the conventional print and optional small-size masters separately."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from comparison import read
from continuum_data import EXTERNAL,cohort
from cross_size import more_sizes
from dense_study import DENSE
from geometry_fit import RESOLUTION
from highres import ACGJM,IPAMJ
from metrics import save_json
from native_study import analyze
from prepare import digest
from screen_study import read_path
from solid_fit import SIZES,PRINT_LIMIT,TEXT_LIMIT,REFINE_ROUNDS,fit,text_fit

MODES={"solid13":"print13","optical13":"solid13","webcut16":"refit16"}


def plan(root,label,*,create=False):
    source=MODES[label]
    folder=root/label
    path=folder/"selection.json"
    config={"parent":digest(root/source/"selection.json"),"winner":label,"source":source,
            "inputs":list(SIZES),"resolution":RESOLUTION,"grid":DENSE,
            "peer":digest(root/"peer-image/selection.json"),"ink_loss":PRINT_LIMIT if label!="optical13" else TEXT_LIMIT,
            "rounds":0 if label!="optical13" else REFINE_ROUNDS}
    if create and not path.exists():
        folder.mkdir(exist_ok=True)
        save_json(path,config)
    if read(path)!=config:
        raise ValueError("optical setup changed")
    return config,digest(path)


def cache(root,part,batch,source="print13"):
    if part!="gj":
        return None
    folder=root/"repairs"/source
    log=folder/"audit.json"
    if not log.exists():
        return None
    from geometry_study import inputs
    original,setup=inputs(root,source)
    controls=read(log)
    path=folder/"paths.json.gz"
    if (original!=batch or setup!=controls["config"] or controls["vectors"]!=digest(path)
        or setup["sizes"]!=list(SIZES)):
        raise ValueError("stale outline cache")
    with gzip.open(path,"rt") as f:
        return {r["index"]:r for r in json.load(f)}


def apply(root,label,batch,obs,*,cached=None):
    plan(root,label)
    if label!="optical13":
        return fit(root,batch,obs,cached=cached)
    return text_fit(batch,obs)


def run(root,label,part):
    rows,teacher,order=cohort(root,part)
    config,token=plan(root,label,create=True)
    folder=root/label/part
    folder.mkdir(exist_ok=True)
    key=MODES[label]
    src=root/key/part
    batch=read_path(src,key,order,config["parent"])
    obs=acquire(teacher,{s:np.arange(len(rows)) for s in SIZES})
    trial=folder/"selected.json.gz"
    cfg={"parent":digest(src/f"{key}.json.gz"),"selection":token,"order":order}
    if not trial.exists():
        cached=cache(root,part,batch,key) if label!="optical13" else None
        result,edits=apply(root,label,batch,obs,cached=cached)
        with gzip.open(trial,"wt") as f:
            json.dump(result,f)
        save_json(trial.with_suffix(""),{"config":cfg,"edits":edits,"vectors":digest(trial)})
    log=read(trial.with_suffix(""))
    if log["config"]!=cfg or log["vectors"]!=digest(trial):
        raise ValueError("unverified trial")
    with gzip.open(trial,"rt") as f:
        result=json.load(f)
    edits={int(k):v for k,v in log["edits"].items()}
    report={"correction":[(28000 if label!="optical13" else 29000) if i in edits else 0
        for i in range(len(rows))],"edits":edits,"parent":cfg["parent"]}
    audit=analyze(folder,label,ACGJM if part.endswith("gj") else IPAMJ,rows,teacher,order,
                  obs,result,report,token,grid=DENSE)
    if label=="webcut16":
        from canvas_fit import images,measure
        from quality import compare

        web,clips=images(teacher,part)
        if any(clips.values()):
            raise ValueError("clipped web teacher")
        original=compare(web,*measure(batch),teacher.ids)
        rendered=compare(web,*measure(result),teacher.ids)
        save_json(folder/"browser.json",rendered)
        lost=[i for i,(a,b) in enumerate(zip(original["rows"],rendered["rows"],strict=True))
              if a["pass"] and not b["pass"]]
        print("browser",original["passed"],rendered["passed"],"regression",lost,flush=True)
    earlier=read(src/f"{key}-summary.json")
    if (audit["display_failures"] or not set(audit["acquisition_misses"])<=set(earlier["acquisition_misses"])):
        raise ValueError("unexpected native regression")
    scores=more_sizes(teacher,folder/f"{label}.otf",teacher.ids,EXTERNAL)
    save_json(folder/f"{label}-external.json",scores)
    print(label,part,len(edits),scores["passed"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label",choices=sorted(MODES))
    p.add_argument("part",choices=("cal_test","view_gj","gj"))
    a=p.parse_args()
    run(a.root,a.label,a.part)
