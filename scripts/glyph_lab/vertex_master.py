"""Attach the trained vertex model to the 13-image master before preflight."""
from pathlib import Path
import json

from comparison import read
from metrics import save_json
from node_lines import RECIPES
from node_trial import enhance
from nodes_predict import BINARY, decode, infer
from prepare import digest

LABEL="vertex13"
WEIGHTS=Path("nodes/node-a/epoch-032.bpk")
BATCH=48


def plan(root,parent,create=False):
    p=root/LABEL/"selection.json"
    params={"winner":LABEL,"parent":parent,"weights":digest(root/WEIGHTS),
            "model":digest(BINARY),"profiles":json.loads(json.dumps(RECIPES)),
            "batch":BATCH,"device":"wgpu"}
    if create and not p.exists():
        history=read(root/WEIGHTS.parent/"training.json")
        if len(history)!=32 or history[-1]["epoch"]!=32 or history[-1]["device"]!="wgpu":
            raise ValueError("untrained drawing model")
        p.parent.mkdir(exist_ok=True)
        save_json(p,params)
    if read(p)!=params:
        raise ValueError("unexpected vertex model")
    return digest(p)


def locate(root,part,order,base):
    folder=root/WEIGHTS.parent/(part+"-0-032-wgpu-00")
    out=folder/"line-sharp-dense"
    entry=read(out/"proposal.json")
    audit=folder/"audit.json"
    meta=read(audit)["config"]
    wanted={"parent":digest(base),"input":digest(audit),"mode":"dense","method":"line"}
    if (meta["model"]!=digest(BINARY) or meta["weights"]!=digest(root/WEIGHTS)
        or meta["part"]!=part or meta["order"]!=order or meta["device"]!="wgpu" or
        meta["origin"]!=[0,0] or meta["source"]!=digest(root/"nodes/fit-4/manifest.json")
        or entry["config"]!=wanted or entry["paths"]!=digest(out/"edited.json.gz")):
        raise ValueError("vertex proposals do not belong to this master")
    return out/"edited.json.gz",digest(out/"proposal.json"),entry["events"]


def restore(root,batch,images):
    from preflight import pack
    paths=[]
    events={}
    for j in range(0,len(batch["paths"]),BATCH):
        s=slice(j,j+BATCH)
        obs={size:raw[s] for size,raw in images.items()}
        pred=decode(*infer(obs[512],root/WEIGHTS))
        part,changes=enhance(pack(batch["paths"][s]),pred,obs,"dense")
        paths.extend(part["paths"])
        events.update({j+k:v for k,v in changes.items()})
    return pack(paths),events
