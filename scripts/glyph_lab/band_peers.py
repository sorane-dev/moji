"""Select interchangeable MJ positives by hidden stroke geometry, for training only.

Pair IPAmj images with KAGE renders of the same strokes in other training
characters where possible. Never use validation or evaluation geometry here.
"""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from band_dictionary import Dictionary, GROUP
from band_model import geometry
from comparison import read
from metrics import save_json
from prepare import digest

SEED=827133


def adjacent(net, seed=SEED):
    rng=np.random.default_rng(seed)
    groups=defaultdict(list)
    for i,row in enumerate(net.entries):
        k,x=geometry(net.prog[row["master"]],row)
        groups[(row["axis"],row["flip"],k)].append((i,x))
    target=np.arange(len(net.entries))
    for members in groups.values():
        if len(members)<2:
            continue
        ids=np.asarray([i for i,_ in members])
        x=np.stack([v for _,v in members]).astype(np.float32)
        master=np.asarray([net.entries[i]["master"] for i in ids])
        for j in range(0,len(x),48):
            part=x[j:j+48]
            sq=np.square(part[:,None]-x[None,:]).sum(-1)
            distances=np.sqrt(sq)
            possible=((distances.mean(2)<=.075)&(distances.max(2)<=.18)&
                (master[j:j+48,None]!=master[None,:]))
            cost=distances.mean(2)+.20*distances.max(2)
            for k,row in enumerate(possible):
                accepted=np.flatnonzero(row)
                if not len(accepted):
                    continue
                order=np.argsort(cost[k,accepted],kind="stable")
                pick=int(rng.choice(accepted[order[:16]]))
                target[ids[j+k]]=ids[pick]
    return target


def run(root):
    net=Dictionary(root)
    path=root/GROUP/"paired"
    info=read(path/"data.json")
    if info["parent"]!=digest(root/GROUP/"dictionary.json") or info["n"]!=len(net.entries):
        raise ValueError("wrong training dictionary")
    dest=path/"peers.json"
    pairs=adjacent(net)
    used=int(np.count_nonzero(pairs!=np.arange(len(pairs))))
    spec={"n":len(pairs),"other":used,"seed":SEED,"parent":digest(path/"data.json"),"outputs":{}}
    for view in ("ref","src","dst"):
        f=path/f"{view}.raw"
        if info["outputs"][view]!=digest(f):
            raise ValueError("training raster changed")
        previous=np.fromfile(f,np.uint8).reshape(len(pairs),-1)
        target=path/f"peer-{view}.raw"
        with target.open("xb") as stream:
            previous[pairs].tofile(stream)
        spec["outputs"][view]=digest(target)
    spec["pairs"]=pairs.tolist()
    save_json(dest,spec)
    print("training geometry",used,len(pairs),len(set(pairs)),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    run(p.parse_args().root)
