"""Measure whether residual CFF path defects can be removed without new scans."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from comparison import read
from editions import FOLDERS
from metrics import save_json
from outline_cleanup import review,first,PANELS as FIVE,single,priority
from outline_health import valid
from prepare import digest
from preflight import pack
from scale_collect import PANELS

GROUP="cleaned"
SOURCES={**FOLDERS,"safe125":"peer-bridge","peer1":"peer-image"}


def load(root,label):
    path=root/SOURCES[label]/"gj"/f"{label}.json.gz"
    audit=root/"health"/f"{label}-32.json"
    input_font=root/f"proof-{label}"/"gj-local-preview.otf"
    book=read(audit)
    f=book["config"]["font"]
    if digest(input_font)!=f or digest(path)!=read(path.with_suffix(""))["paths"]:
        raise ValueError("unexpected starting paths")
    with gzip.open(path,"rt") as reader:
        raw=json.load(reader)
    rows=book["rows"]
    if len(raw["paths"])!=len(rows):
        raise ValueError("invalid character count")
    flagged=[i for i,r in enumerate(rows) if not valid(r)]
    config={"source":label,"paths":digest(path),"font":f,"audit":digest(audit),
            "positions":flagged,"schema":1}
    return raw,flagged,config


def refine(root,label):
    folder=root/GROUP/label
    original,ids,config=load(root,label)
    doc=read(folder/"pilot.json")
    path=folder/"pilot.json.gz"
    if config!=doc["config"] or digest(path)!=doc["result"]:
        raise ValueError("stale cleanup trials")
    with gzip.open(path,"rt") as f:
        trials=json.load(f)
    choices=[]
    sizes=tuple(doc["sizes"])
    for i,row in zip(ids,trials,strict=True):
        if row["index"]!=i:
            raise ValueError("trial order changed")
        if not row["valid"] or any(row["misses"]):
            result=single(original["paths"][i],sizes)
            if result and (not row["valid"] or priority(result)<priority(row)):
                row=dict(result,index=i)
            print(label,i,row.get("kind","-"),row.get("misses","invalid"),flush=True)
        choices.append(row)
    with gzip.open(folder/"second.json.gz","wt") as f:
        json.dump(choices,f)
    changes=Counter("invalid" if not r["valid"] else "diff" if any(r["misses"]) else "pass" for r in choices)
    save_json(folder/"second.json",{"config":config,"result":digest(folder/"second.json.gz"),
                "sizes":sizes,"counts":dict(changes)})
    print("second",label,dict(changes),flush=True)


def run(root,label):
    folder=root/GROUP/label
    folder.mkdir(parents=True,exist_ok=True)
    batch,flagged,config=load(root,label)
    subset=[batch["paths"][i] for i in flagged]
    if any(valid(item) for item in review(pack(subset))):
        raise ValueError("invalid list of defects")
    sizes=FIVE if label in ("safe125","peer1") else tuple(sorted(PANELS))
    out=first(subset,sizes)
    results=[]
    for original,value in zip(flagged,out,strict=True):
        if value is None:
            results.append({"index":original,"valid":False})
        else:
            results.append(dict(value,index=original))
    with gzip.open(folder/"pilot.json.gz","wt") as f:
        json.dump(results,f)
    changes=Counter("invalid" if not row["valid"] else "diff" if any(row["misses"]) else "pass" for row in results)
    save_json(folder/"pilot.json",{"config":config,"result":digest(folder/"pilot.json.gz"),
                                    "sizes":sizes,"counts":dict(changes)})
    print("pilot",label,dict(changes),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("labels",nargs="+",choices=list(SOURCES))
    p.add_argument("--refine",action="store_true")
    args=p.parse_args()
    for k in args.labels:
        (refine if args.refine else run)(args.root,k)
