"""Tighten the existing browser cut without introducing an outline defect."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from canvas_fit import grade,measure
from comparison import read
from endpoint_fit import clear
from knot_fit import seek,choose,native
from metrics import save_json
from preflight import certify,pack
from prepare import digest
from solid_study import plan as previous
from web_pulse import EXTENT,MAX_SHIFT,SCALES,SEED,proposals
from web_sites import load

PARENT="webcut16"
LABEL="pulse16"
CONFIG={"seed":SEED,"extent":list(EXTENT),"scale":list(SCALES),
        "cap":MAX_SHIFT,"width":28,"depth":9,"budget":.0015,
        "allowance":.0015,"keep":8}


def policy(root,*,create=False):
    cfg={"parent":previous(root,PARENT)[1],"source":PARENT,
         "winner":LABEL,"config":CONFIG}
    path=root/LABEL/"selection.json"
    if create and not path.exists():
        path.parent.mkdir(exist_ok=True)
        save_json(path,cfg)
    if read(path)!=cfg:
        raise ValueError("browser policy changed")
    return digest(path)


def search(start,obs,web):
    c=CONFIG
    return seek(start,obs,web,propose=proposals,rounds=c["depth"],width=c["width"],
                directions=c["keep"],budget=c["budget"],allowance=c["allowance"],keep_all=True)


def accept(path):
    return clear(path) and certify(path)


def best(start,obs,web,data):
    c=CONFIG
    chosen,flags,steps=choose(start,data,budget=c["budget"],allowance=c["allowance"],valid=accept)
    before=np.asarray(data["initial"])
    checked,_=grade(web,*measure(chosen))
    if not np.array_equal(flags,checked) or np.any(flags>before):
        raise ValueError("web verification mismatch")
    ft,_=native(chosen["paths"],obs,np.arange(len(steps)))
    if ft[steps>0].any():
        raise ValueError("measured view regression")
    print("pulse",len(steps),int((steps>0).sum()),int((flags.sum(1)==0).sum()),
        flags.sum(0).tolist(),"lost",int((flags>=8).any(1).sum()),flush=True)
    return chosen,steps


def compose(batch,which,paths,steps):
    final=batch["paths"].copy()
    codes=[0]*len(final)
    for i,v,k in zip(which,paths["paths"],steps,strict=True):
        final[i]=v
        codes[i]=int(30000+k) if k else 0
    return pack(final),codes


def infer(root,batch,obs,web):
    from joint_fit import take
    policy(root)
    flags,_=grade(web,*measure(batch))
    idx=np.flatnonzero(flags.any(1))
    if not len(idx):
        return batch,[0]*len(batch["paths"])
    start=pack([batch["paths"][i] for i in idx])
    ft,inputs=take(obs,idx),take(web,idx)
    return compose(batch,idx,*best(start,ft,inputs,search(start,ft,inputs)))


def run(root,part):
    token=policy(root,create=True)
    start,obs,web,cfg=load(root,PARENT,part)
    folder=root/LABEL/part
    folder.mkdir(exist_ok=True)
    path=folder/"cases.json.gz"
    doc=folder/"cases.json"
    cfg=dict(cfg,selection=token)
    if not doc.exists():
        data=search(start,obs,web)
        with gzip.open(path,"wt") as f:
            json.dump(data,f,separators=(",",":"))
        save_json(doc,{"config":cfg,"cases":digest(path)})
    if read(doc)!={"config":cfg,"cases":digest(path)}:
        raise ValueError("changed canvas candidates")
    with gzip.open(path,"rt") as f:
        data=json.load(f)
    if data["initial"]!=cfg["web"]:
        raise ValueError("subset mismatch")
    selected,steps=best(start,obs,web,data)
    compressed=folder/"edits.json.gz"
    with gzip.open(compressed,"wt") as f:
        json.dump(selected,f)
    save_json(folder/"edits.json",{"cases":digest(doc),"trial":digest(compressed),"steps":steps.tolist()})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part")
    a=p.parse_args()
    run(a.root,a.part)
