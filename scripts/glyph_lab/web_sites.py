"""Read the measured inputs of difficult characters without reference outlines."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from canvas_fit import grade,images,measure
from comparison import read
from continuum_data import cohort
from editions import FOLDERS
from joint_fit import take
from knot_fit import baseline
from metrics import save_json
from preflight import pack
from prepare import digest
from scale_collect import PANELS


def inputs(root,label,part):
    folder=root/FOLDERS[label]/part
    rows,teacher,order=cohort(root,part)
    record=folder/f"{label}.json"
    doc=read(record)
    vectors=folder/f"{label}.json.gz"
    if (doc["ordering"]!=order or digest(vectors)!=doc["paths"] or
        digest(folder.parent/"selection.json")!=doc["selection"] or
        teacher.ids!=[x["id"] for x in doc["rows"]]):
        raise ValueError("stale browser master")
    with gzip.open(vectors,"rt") as stream:
        batch=json.load(stream)
    web,leak=images(teacher,part)
    if any(leak.values()):
        raise ValueError("missing canvas observations")
    flags,_=grade(web,*measure(batch))
    idx=np.flatnonzero(flags.any(1))
    subset=pack([batch["paths"][i] for i in idx])
    obs=acquire(teacher,{s:idx for s in PANELS})
    controls=take(web,idx)
    cfg={"base":label,"order":order,"source":digest(record),"positions":idx.tolist(),
         "web":flags[idx].tolist(),"part":part}
    return subset,obs,controls,cfg


def collect(root,label,part):
    folder=root/"web-sites"/label/part
    folder.mkdir(exist_ok=True,parents=True)
    batch,obs,web,cfg=inputs(root,label,part)
    canvas,_,native,sites=baseline(batch,obs,web)
    if canvas.tolist()!=cfg["web"]:
        raise ValueError("font subset changed measurements")
    keys=[f"ft{s}" for s in obs]+[f"web{s}" for s in web]
    file=folder/"panels.npz"
    np.savez_compressed(file,**dict(zip(keys,[*obs.values(),*web.values()],strict=True)))
    save_json(folder/"subset.json",{"config":cfg,"observations":digest(file),
                                    "sites":sites,"native":native.tolist()})
    print(label,len(native),"live",sum(bool(s) for s in sites),
          "demands",np.bincount([len(q) for q in sites]).tolist(),flush=True)
    for size in web:
        gaps=np.array([g for q in sites for s,y,x,d,g in q if s==size])
        if len(gaps):
            print("distances",size,len(gaps),np.percentile(gaps,[0,10,25,50,75,90,100]),flush=True)
        for i in np.flatnonzero(canvas[:,list(web).index(size)]>=8):
            print("lost",cfg["positions"][i],sites[i],flush=True)


def load(root,label,part):
    folder=root/"web-sites"/label/part
    doc=read(folder/"subset.json")
    file=folder/"panels.npz"
    cfg=doc["config"]
    source=root/FOLDERS[label]/part
    record=source/f"{label}.json"
    path=source/f"{label}.json.gz"
    if (cfg["source"]!=digest(record) or read(record)["paths"]!=digest(path)
        or digest(file)!=doc["observations"] or cfg["base"]!=label or cfg["part"]!=part):
        raise ValueError("stale measured panels")
    with np.load(file,allow_pickle=False) as z:
        obs={int(k[2:]):z[k] for k in z if k.startswith("ft")}
        web={int(k[3:]):z[k] for k in z if k.startswith("web")}
    with gzip.open(path,"rt") as stream:
        batch=json.load(stream)
    return pack([batch["paths"][i] for i in cfg["positions"]]),obs,web,cfg


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label",choices=FOLDERS)
    p.add_argument("part")
    a=p.parse_args()
    collect(a.root,a.label,a.part)
