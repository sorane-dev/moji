"""Compiled outline tests after editing with learned quarter-pixel vertices."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from canvas_fit import grade
from comparison import read
from grid_data import UNTOUCHED
from joint_fit import take
from master_score import TESTS,evaluate
from metrics import save_json
from node_lines import glyph_points,proposals
from nodes_study import predict
from panels_data import load
from panels_fit import SIZES
from polish import likeness
from preflight import pack
from prepare import digest
from scale_data import teach
from single_precision import render

MODES=("solo","safe","dense")


def best(paths,choices,obs,mode):
    """Select by the supplied masks. Use no reference at missing sizes."""
    expected=set(SIZES if mode=="dense" else (512,))
    if mode not in MODES or set(obs)!=expected or len(paths)!=len(choices):
        raise ValueError("wrong observations")
    grids=(512,) if mode=="solo" else SIZES
    base,_,over=render(pack(paths),"mj",grids)
    ref={s:obs[s] if s in obs else base[s] for s in grids}
    original,prior=grade(ref,base,over)
    starting=likeness(obs[512],base[512])
    result=paths.copy()
    changes={}
    candidates=[]
    for i,group in enumerate(choices):
        candidates.extend((i,*row) for row in group)
    if not candidates:
        return result,changes
    ids=np.asarray([v[0] for v in candidates])
    predicted,_,bound=render(pack([v[-1] for v in candidates]),"mj",grids)
    failures,average=grade(take(ref,ids),predicted,bound)
    final=likeness(obs[512][ids],predicted[512])
    good=(failures<=original[ids]).all(1)&(final>starting[ids]+1e-8)
    scores=final-starting[ids]
    if mode=="dense":
        scores+=.25*(average-prior[ids])
    high=np.zeros(len(paths))
    for j in np.flatnonzero(good):
        i,name,count,path=candidates[j]
        if scores[j]>high[i]:
            high[i]=scores[j]
            changes[i]={"method":name,"lines":count,"gain":float(final[j]-starting[i])}
            result[i]=path
    return result,changes


def enhance(batch,pred,obs,mode,*,generator=proposals):
    start=monotonic()
    out=[]
    actions={}
    for j in range(0,len(batch["paths"]),16):
        sl=slice(j,j+16)
        paths=batch["paths"][sl]
        fields=[glyph_points(pred,k+j) for k in range(len(paths))]
        options=[list(generator(v,points)) for v,points in zip(paths,fields,strict=True)]
        result,edits=best(paths,options,take(obs,sl),mode)
        out.extend(result)
        actions.update({j+k:data for k,data in edits.items()})
        if not j%128 or len(out)==len(batch["paths"]):
            print(mode,len(out),len(actions),round(monotonic()-start,2),flush=True)
    return pack(out),actions


def source(root,part,teacher,parent):
    full,order,incoming,_=load(root,part)
    if parent=="peer":
        path=root/"panels"/part/"seed.json.gz"
    elif parent in ("panel","sharp"):
        directory=root/"panels"/part/"adaptive-12-staged0.003" if parent=="panel" else root/"master"/part/"sharp-8"
        path=directory/"paths.json.gz"
        doc=read(directory/("proposal.json" if parent=="panel" else "chosen.json"))
        if digest(path)!=doc["vectors"] or doc["config"]["order"]!=order:
            raise ValueError("invalid measured master")
        with gzip.open(path,"rt") as f:
            incoming=json.load(f)
    else:
        raise ValueError("unknown master source")
    index={k:j for j,k in enumerate(full.ids)}
    if any(name not in index for name in teacher.ids):
        raise ValueError("missing predecessor")
    return pack([incoming["paths"][index[name]] for name in teacher.ids]),digest(path)


def report(teacher,folder,batch,meta,**extra):
    folder.mkdir(exist_ok=True)
    font=folder/"local.otf"
    images,nbytes,overflow=render(batch,"mj",SIZES,out=font)
    source={s:teach(teacher,s) for s in SIZES}
    flags,_=grade(source,images,overflow)
    grids=TESTS if len(teacher.ids)>120 else {"heldout":UNTOUCHED}
    summary=evaluate(teacher,font,folder/"curve",meta["parent"],groups=grids)
    native=likeness(source[512],images[512])
    result=dict(summary,all=int((~flags.any(1)).sum()),five=int((~flags[:,[2,6,9,11,12]].any(1)).sum()),
                n=len(teacher.ids),native=float(native.mean()),lost=int((flags>=8).any(1).sum()),
                broken=(flags>0).sum(0).tolist(),bytes=nbytes)
    save_json(folder/"summary.json",{"meta":meta,"result":result,"font":digest(font),
              "flags":flags.tolist(),"coverage":native.tolist(),**extra})
    print(folder.name,result,flush=True)
    return result


def run(root,section,epoch,part,limit,device,parent,mode,method="line"):
    teacher,dest,pred=predict(root,section,epoch,part,limit,device)
    batch,token=source(root,part,teacher,parent)
    if mode!="dense" and parent!="peer":
        raise ValueError("a one-image benchmark cannot use dense initial geometry")
    meta={"parent":token,"input":digest(dest/"audit.json"),"mode":mode,"method":method}
    folder=dest/f"{method}-{parent}-{mode}"
    data=folder/"proposal.json"
    file=folder/"edited.json.gz"
    if not data.exists():
        folder.mkdir(exist_ok=True)
        obs={s:teach(teacher,s) for s in (SIZES if mode=="dense" else (512,))}
        generator=proposals
        if method!="line":
            from node_arcs import curves
            generator=curves
        trial,events=enhance(batch,pred,obs,mode,generator=generator)
        with gzip.open(file,"wt",compresslevel=1) as f:
            json.dump(trial,f)
        save_json(data,{"config":meta,"events":events,"paths":digest(file)})
    doc=read(data)
    if doc["config"]!=meta or doc["paths"]!=digest(file):
        raise ValueError("changed proposal")
    with gzip.open(file,"rt") as f:
        result=json.load(f)
    baseline=dest/f"baseline-{parent}"
    if not (baseline/"summary.json").exists():
        report(teacher,baseline,batch,{"parent":token})
    previous=read(baseline/"summary.json")
    if previous["meta"]["parent"]!=token or previous["font"]!=digest(baseline/"local.otf"):
        raise ValueError("mismatched baseline")
    records=Counter(item["method"] for item in doc["events"].values())
    print(records,flush=True)
    report(teacher,folder,result,meta,edits=records,proposal=digest(data))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("--part",choices=("validation","independent","gj","reserve"),default="validation")
    p.add_argument("--limit",type=int,default=0)
    p.add_argument("--device",choices=("wgpu","flex"),default="wgpu")
    p.add_argument("--source",choices=("peer","panel","sharp"),default="peer")
    p.add_argument("--mode",choices=MODES,default="solo")
    p.add_argument("--method",choices=("line","curve"),default="line")
    a=p.parse_args()
    run(a.root,a.section,a.epoch,a.part,a.limit,a.device,a.source,a.mode,a.method)
