"""Select a small-grid confidence blend by proper scores on validation only."""
import argparse
from pathlib import Path

import numpy as np
from comparison import read
from exposure import BINARY,CACHE,GROUP,checkpoint,observe,training
from metrics import save_json
from prepare import digest

EPOCHS={"dense":(1,3,6,10,14,17,18),"phase":(1,2,4,6,9,12)}
MIX=(0.,.1,.25,.4,.55,.7,1.)
SCALES=(24,48)


def archive(root,part,s):
    file=root/CACHE/part/f"grid{s}.npz"
    token=digest(file)
    if token!=read(file.parent/"summary.json")["results"][str(s)]["source"]:
        raise ValueError("incorrect conditional input features")
    with np.load(file,allow_pickle=False) as d:
        ids=d["idx"]
        y=d["y"]
        x=d["x"]
    if len(ids)!=len(y) or len(x)!=len(y) or not np.isfinite(x).all():
        raise ValueError("incomplete conditional features")
    return token,ids,x[:,4].astype(float),y


def readout(root,s,part,stage,e,source):
    path=root/GROUP/("assess" if stage=="dense" else "adapted")/part/f"grid{s}-{e:02}-flex.json"
    if part!="validation" and not path.exists():
        observe(root,s,e,part,device="flex",stage=stage)
    pdf=path.with_suffix(".npy")
    doc=read(path)
    meta=doc["meta"]
    weights=checkpoint(root,s,e,stage)
    if (meta["source"]!=source or meta["weights"]!=digest(weights) or meta["epoch"]!=e
        or meta["device"]!="flex" or meta["binary"]!=digest(BINARY) or
        meta["input"]!=digest(training(root,s,stage)) or doc["output"]!=digest(pdf)):
        raise ValueError("stale GPU exposure predictions")
    z=np.load(pdf,allow_pickle=False)
    if z.ndim!=2 or z.shape[1]!=3 or not np.isfinite(z).all():
        raise ValueError("wrong GPU outputs")
    return z[:,1:].astype(float),digest(weights)


def score(logits,y):
    if logits.shape!=(len(y),) or not np.isfinite(logits).all():
        raise ValueError("expected one logit per requested site")
    focus=y[:,2]>0
    sign=np.where(y[:,0]>=128,1.,-1.)
    wrong=(logits>=0)!=(sign>0)
    critical=wrong&focus
    loss=np.logaddexp(0.,-sign*logits)
    # Use a proper scoring rule. The sparse structural subset alone is noisy.
    objective=float(np.average(loss,weights=1+4*focus))
    return {"count":len(y),"critical":int(focus.sum()),"error":int(wrong.sum()),
            "severe":int(critical.sum()),"score":objective}


def mix(prior,terms,cfg):
    if not cfg["keys"]:
        return prior.copy()
    pair=np.stack([terms[k] for k in cfg["keys"]]).mean(0)
    prob=(1-cfg["decision"])*pair[:,0]+cfg["decision"]*pair[:,1]
    return (1-cfg["alpha"])*prior+cfg["alpha"]*prob


def configurations():
    groups=[[(stage,e)] for stage,epochs in EPOCHS.items() for e in epochs]
    groups+= [[("dense",e) for e in (10,14,17,18)],[("phase",e) for e in (4,6,9,12)],
              [("dense",17),("dense",18),("phase",6),("phase",9),("phase",12)]]
    yield {"keys":[],"alpha":0.,"decision":0.}
    for members in groups:
        for fraction in MIX[1:]:
            for branch in (0.,.5,1.):
                yield {"keys":[f"{a}-{e}" for a,e in members],"alpha":fraction,"decision":branch}


def choose(root,s):
    source,_,prior,y=archive(root,"validation",s)
    terms={}
    weights={}
    for stage,epochs in EPOCHS.items():
        for e in epochs:
            name=f"{stage}-{e}"
            terms[name],weights[name]=readout(root,s,"validation",stage,e,source)
    trials=[]
    for cfg in configurations():
        trials.append({"config":cfg,"metrics":score(mix(prior,terms,cfg),y)})
    outcome=min(trials,key=lambda row:row["metrics"]["score"])
    path=root/GROUP/f"selected-{s}.json"
    if path.exists():
        raise FileExistsError(path)
    save_json(path,{"size":s,"source":source,"binary":digest(BINARY),"weights":weights,
        "selected":outcome,"options":trials})
    print("selected",s,trials[0]["metrics"],outcome,flush=True)


def evaluate(root,s,part):
    path=root/GROUP/f"selected-{s}.json"
    doc=read(path)
    if doc["selected"]!=min(doc["options"],key=lambda row:row["metrics"]["score"]) or doc["size"]!=s:
        raise ValueError("exposure choice modified")
    selected=doc["selected"]["config"]
    source,ids,prior,y=archive(root,part,s)
    terms={}
    for k in selected["keys"]:
        stage,epoch=k.split("-")
        terms[k],weight=readout(root,s,part,stage,int(epoch),source)
        if weight!=doc["weights"][k]:
            raise ValueError("changed GPU weights")
    z=mix(prior,terms,selected)
    dest=root/GROUP/"mixed"/part
    dest.mkdir(parents=True,exist_ok=True)
    file=dest/f"grid{s}.npy"
    np.save(file,z)
    a,b=score(prior,y),score(z,y)
    change=(prior>=0)!=(z>=0)
    data={"before":a,"after":b,"modified_glyphs":int(len(np.unique(ids[change,0]))),
          "changed":int(change.sum()),"weights":digest(path),"source":source,"file":digest(file)}
    save_json(file.with_suffix(".json"),data)
    print(part,s,a,b,data["modified_glyphs"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("size",type=int,choices=SCALES)
    p.add_argument("tasks",nargs="+",choices=("select","validation","independent","gj"))
    a=p.parse_args()
    for name in a.tasks:
        if name=="select":
            choose(a.root,a.size)
        else:
            evaluate(a.root,a.size,name)
