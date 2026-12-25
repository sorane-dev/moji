"""Train the four-start classifier. Select a score cutoff without test labels."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from comparison import read
from entry_data import HEADS,KEY,PARTS,SEED,dataset
from metrics import save_json
from prepare import ROOT,digest

EXE=ROOT/"target/release/examples/glyph_entry"
BATCH=128
EPOCHS=13
CANDIDATES=(1,2,4,6,8,10,12,13)
MODES=("paired","context","guide","second")
LIMIT=.005


def config(root,variant):
    if variant not in MODES:
        raise ValueError("unknown input")
    return {"executable":digest(EXE),"batch":BATCH,"seed":SEED+(variant=="second"),
        "input":"paired" if variant=="second" else variant,"mode":variant,
        "epochs":EPOCHS,"device":"wgpu","training":digest(root/KEY/"train/index.json")}


def train(root,variant):
    p=root/KEY/"train"
    spec=config(root,variant)
    folder=root/KEY/variant
    summary,records,valid=dataset(root,"train",verify=True)
    if not np.all((records[valid,2]>=0)&(records[valid,2]<len(HEADS))):
        raise ValueError("unexpected training labels")
    if folder.exists():
        raise FileExistsError(folder)
    cmd=[EXE,"--device","wgpu","--input",p/"patches.raw","--labels",p/"targets.tsv",
        "--batch",str(BATCH),"--epochs",str(EPOCHS),"--view",spec["input"],"--seed",str(spec["seed"]),
        "--out",folder]
    subprocess.run(cmd,check=True)
    history=read(folder/"training.json")
    if (len(history)!=EPOCHS or any(row["n"]!=summary["eligible"] or row["device"]!="wgpu"
        or row["epoch"]!=j or row["view"]!=spec["input"] or row["seed"]!=spec["seed"]
        or row["batch"]!=BATCH or row["initial"] is not None
        or Path(row["labels"]).resolve()!=(p/"targets.tsv").resolve()
        or Path(row["input"]).resolve()!=(p/"patches.raw").resolve()
        for j,row in enumerate(history,1))):
        raise ValueError("unverified training split")
    save_json(folder/"model.json",{"config":spec,"log":digest(folder/"training.json"),
        "checkpoints":{str(e):digest(folder/f"epoch-{e:03}.bpk") for e in CANDIDATES}})


def model(root,variant):
    folder=root/KEY/variant
    data=read(folder/"model.json")
    if (config(root,variant)!=data["config"] or digest(folder/"training.json")!=data["log"] or
        any(data["checkpoints"][str(e)]!=digest(folder/f"epoch-{e:03}.bpk") for e in CANDIDATES)):
        raise ValueError("model or history modified")
    return data,digest(folder/"model.json")


def predict(root,part,name,epoch,*,device="wgpu",view=None):
    spec=config(root,name)
    directory=root/KEY/name
    actual=view or spec["input"]
    if epoch not in CANDIDATES or actual not in ("guide","context","paired"):
        raise ValueError("unknown start model")
    with tempfile.TemporaryDirectory() as folder:
        out=Path(folder)/"forecast"
        cmd=[EXE,"--input",root/KEY/part/"patches.raw","--device",device,
            "--initial",directory/f"epoch-{epoch:03}.bpk","--view",actual,
            "--batch",str(BATCH),"--out",out]
        subprocess.run(cmd,check=True,env={**os.environ,"RAYON_NUM_THREADS":"2"})
        scores=np.fromfile(out,dtype="<f4").reshape(-1,len(HEADS))
    if not np.isfinite(scores).all() or len(scores)!=read(root/KEY/part/"index.json")["total"]:
        raise ValueError("incomplete prediction")
    return scores.astype(float)


def margin(scores):
    if scores.ndim!=2 or scores.shape[1]!=len(HEADS) or not np.isfinite(scores).all():
        raise ValueError("invalid four-start logits")
    classes=scores.argmax(1)
    alternatives=scores.copy()
    alternatives[np.arange(len(scores)),classes]=-np.inf
    return classes,scores.max(1)-alternatives.max(1)


def stats(y,classes,accept):
    good=(y>=0)&(y<len(HEADS))
    controls=y==0
    chosen=np.where(accept,classes,0)
    change=(chosen!=0)&good
    correct=(chosen==y)&change
    return {"n":int(good.sum()),"positive":int((y>0).sum()),"controls":int(controls.sum()),
        "raw":int(((classes==y)&good).sum()),"recovered":int(correct.sum()),
        "changed":int(change.sum()),"false":int((change&controls).sum()),
        "mistaken":int((change&~controls&(chosen!=y)).sum()),
        "by_class":[[int((y==k).sum()),int(((y==k)&(chosen==k)).sum())] for k in range(len(HEADS))]}


def calibrate(y,z):
    classes,confidence=margin(z)
    controls=(y==0)
    if not controls.any() or not (y>0).any():
        raise ValueError("need both reference groups")
    allowed=int(LIMIT*controls.sum())
    wrong=np.sort(confidence[controls&(classes!=0)])[::-1]
    threshold=float(wrong[allowed]) if len(wrong)>allowed else -1.
    grade=stats(y,classes,confidence>threshold)
    return {"threshold":threshold,"validation":grade,
            "utility":grade["recovered"]-2*grade["mistaken"]-3*grade["false"]}


def select(root,variant,device):
    _,token=model(root,variant)
    _,rows,valid=dataset(root,"validation",verify=True)
    results=[]
    for e in CANDIDATES:
        z=predict(root,"validation",variant,e,device=device)
        verdict=calibrate(rows[valid,2].astype(int),z[valid])
        results.append(dict(verdict,epoch=e))
        print(variant,e,verdict,flush=True)
    chosen=max(results,key=lambda d:(d["utility"],d["validation"]["raw"]))
    marker=root/KEY/variant/"selection.json"
    save_json(marker,{"model":token,"cap":LIMIT,"device":device,"trials":results,
        "evaluation":digest(root/KEY/"validation/index.json"),"chosen":chosen})


def selection(root,variant):
    marker=root/KEY/variant/"selection.json"
    doc=read(marker)
    if (doc["model"]!=model(root,variant)[1] or doc["cap"]!=LIMIT
        or doc["evaluation"]!=digest(root/KEY/"validation/index.json")
        or doc["chosen"]!=max(doc["trials"],key=lambda d:(d["utility"],d["validation"]["raw"]))):
        raise ValueError("start selection changed")
    return doc["chosen"],digest(marker)


def evaluate(root,variant,part,device):
    option,token=selection(root,variant)
    _,rows,valid=dataset(root,part,verify=True)
    raw=predict(root,part,variant,option["epoch"],device=device)
    guess,confidence=margin(raw)
    trial=stats(rows[valid,2].astype(int),guess[valid],confidence[valid]>option["threshold"])
    path=root/KEY/variant/f"scores-{part}.npy"
    np.save(path,raw)
    save_json(path.with_suffix(".json"),{"selection":token,"part":part,"device":device,
        "images":digest(root/KEY/part/"index.json"),"logits":digest(path),"result":trial})
    print(part,variant,trial,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("name",choices=MODES)
    p.add_argument("tasks",nargs="+",choices=("train","select",*PARTS[1:]))
    p.add_argument("--device",choices=("wgpu","flex"),default="wgpu")
    args=p.parse_args()
    for task in args.tasks:
        if task=="train":
            train(args.root,args.name)
        elif task=="select":
            select(args.root,args.name,args.device)
        else:
            evaluate(args.root,args.name,task,args.device)
