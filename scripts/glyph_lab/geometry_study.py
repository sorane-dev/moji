"""Cache per-glyph mechanical repairs for later independent verification."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

from canvas_fit import raw_font
from cleanup_study import SOURCES
from comparison import read
from geometry_fit import RESOLUTION, choose, finish, valid, PANELS
from metrics import save_json
from prepare import digest
from scale_collect import PANELS as GRID

CACHE="repairs"


def inputs(root,label):
    folder=root/SOURCES[label]/"gj"
    path=folder/f"{label}.json.gz"
    profile=read(folder/f"{label}.json")
    audit=root/"health"/f"{label}-{RESOLUTION}-cubic.json"
    doc=read(audit)
    with gzip.open(path,"rt") as stream:
        batch=json.load(stream)
    mark=hashlib.sha256(raw_font(batch)).hexdigest()
    if (mark!=doc["config"]["font"] or digest(path)!=profile["paths"] or
        doc["config"]["steps"]!=RESOLUTION or not doc["config"]["cubic"] or
        len(batch["paths"])!=len(doc["rows"])):
        raise ValueError("stale geometry audit")
    indices=[i for i,row in enumerate(doc["rows"]) if not valid(row)]
    sizes=PANELS if label=="safe125" else tuple(sorted(GRID))
    config={"source":label,"paths":digest(path),"audit":digest(audit),
            "font":mark,"indices":indices,"sizes":list(sizes),"schema":1}
    return batch,config


def selection(root,label):
    batch,config=inputs(root,label)
    folder=root/CACHE/label
    records=folder/"paths.json.gz"
    doc=read(folder/"audit.json")
    if doc["config"]!=config or doc["vectors"]!=digest(records):
        raise ValueError("stale repair proposals")
    with gzip.open(records,"rt") as f:
        rows=json.load(f)
    return finish(batch,config["indices"],rows,sizes=tuple(config["sizes"]))


def run(root,label,*,retry=False):
    folder=root/CACHE/label
    folder.mkdir(parents=True,exist_ok=True)
    batch,config=inputs(root,label)
    previous={}
    if retry:
        records=folder/"paths.json.gz"
        doc=read(folder/"audit.json")
        if doc["config"]!=config or doc["vectors"]!=digest(records):
            raise ValueError("stale initial results")
        with gzip.open(records,"rt") as f:
            previous={row["index"]:row for row in json.load(f) if row["valid"] and not any(row["misses"])}
    results=[]
    failures=[]
    for j,i in enumerate(config["indices"]):
        row=previous.get(i) or choose(batch["paths"][i],tuple(config["sizes"]))
        if not row or any(row["misses"]):
            failures.append(i)
            print(label,i,"unresolved",row["misses"] if row else None,flush=True)
        results.append(dict(row,index=i) if row else {"index":i,"valid":False})
        if (j+1)%10==0:
            print(label,j+1,"failed",len(failures),flush=True)
    path=folder/"paths.json.gz"
    with gzip.open(path,"wt") as f:
        json.dump(results,f)
    save_json(folder/"audit.json",{"config":config,"failures":failures,"vectors":digest(path)})
    print("complete",label,len(results),failures,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label",choices=sorted(SOURCES))
    p.add_argument("--retry",action="store_true")
    a=p.parse_args()
    run(a.root,a.label,retry=a.retry)
