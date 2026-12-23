"""Input-only starting points for expanding the request policy to 13 grids."""
import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import torch
from comparison import read
from fidelity import Master
from highres import ACGJM
from large_input import SIDE
from metrics import save_json
from peer_bridge import GROUP as BRIDGE,Inspector,policy,predict
from peer_request import process
from prepare import digest
from scale_collect import PANELS
from scale_data import teach
from transfer_data import GROUP as SOURCE,inventory,batches,partition_path
from transfer_study import cohort

GROUP="panels"
PARTS=("fit","validation","independent","gj","reserve","sealed")
LEVELS=tuple(sorted(set(PANELS)-{SIDE}))


def collection(root,part):
    if part=="fit":
        ids=inventory(root,part)["ids"][part]
        teacher=Master(ACGJM,[{"id":k} for k in ids])
        order=digest(root/SOURCE/partition_path(part))
        return teacher,order
    return cohort(root,part)


def prepare(root,part):
    out=root/GROUP/part
    out.mkdir(parents=True,exist_ok=True)
    teacher,order=collection(root,part)
    hashes=inventory(root,part)["hashes"]
    raw=teach(teacher,SIDE)
    if any(sha256(x.tobytes()).hexdigest()!=hashes[v] for x,v in zip(raw,teacher.ids,strict=True)):
        raise ValueError("substituted native image")
    dest=out/"seed.json.gz"
    token=policy(root)[1]
    state={"order":order,"policy":token,"hashes":[hashes[k] for k in teacher.ids]}
    old=root/BRIDGE/part/"requests.json"
    if old.exists():
        info=read(old)
        if info["order"]!=order or info["selection"]!=token:
            raise ValueError("stale initial acquisition")
        path=root/SOURCE/part/"peer1.json.gz"
        with gzip.open(path,"rt") as f:
            vectors=json.load(f)
        parent=read(root/SOURCE/part/"peer1.json")
        if [r["id"] for r in parent["rows"]]!=teacher.ids:
            raise ValueError("wrong source order")
        scores=info["scores"]
        if not np.array_equal(predict(root,np.asarray(info["components"])),scores):
            raise ValueError("priority replay mismatch")
        state.update(previous=digest(path),request=digest(old))
    else:
        def inputs():
            for j,ids,batch,fields in batches(root,part):
                if ids!=teacher.ids[j:j+len(ids)]:
                    raise ValueError("wrong cached glyph order")
                yield j,batch,fields
        inspector=Inspector()
        vectors,_,_,early=process(root,raw,cached=inputs(),verbose=True,inspector=inspector)
        scores=predict(root,inspector.all(early,root)).tolist()
    if len(vectors["paths"])!=len(raw) or len(scores)!=len(raw):
        raise ValueError("incomplete seed")
    if dest.exists():
        raise FileExistsError(dest)
    with gzip.open(dest,"wt",compresslevel=1) as f:
        json.dump(vectors,f)
    save_json(out/"seed.json",{"config":state,"vectors":digest(dest),"priority":scores})
    print("prepared",part,len(raw),flush=True)


def load(root,part):
    folder=root/GROUP/part
    teacher,order=collection(root,part)
    hashes=inventory(root,part)["hashes"]
    data=read(folder/"seed.json")
    path=folder/"seed.json.gz"
    config=data["config"]
    if (config["policy"]!=policy(root)[1] or config["order"]!=order
        or config["hashes"]!=[hashes[k] for k in teacher.ids] or data["vectors"]!=digest(path)):
        raise ValueError("stale starting point")
    if "previous" in config and (config["previous"]!=digest(root/SOURCE/part/"peer1.json.gz") or
        config["request"]!=digest(root/BRIDGE/part/"requests.json")):
        raise ValueError("earlier inputs changed")
    with gzip.open(path,"rt") as f:
        batch=json.load(f)
    return teacher,order,batch,np.asarray(data["priority"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=PARTS)
    args=p.parse_args()
    torch.set_num_threads(1)
    for part in args.parts:
        prepare(args.root,part)
