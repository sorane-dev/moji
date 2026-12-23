"""Evaluate a *compiled* axis on complete held-out Noto glyphs (input: one 512px image).

Check the selected method against real Light, Medium, Bold and the intermediate
SemiBold that never supplied labels. Use the same scoring program for the
new OTF and the earlier per-weight raster models. Source resolutions differ.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from comparison import read
from interpolation import SEMIBOLD
from metrics import save_json
from motion_adapt import MIX,MODELS,adapt,components
from motion_cases import traced,load_face
from motion_data import FOLDER
from motion_font import build
import motion_external
from motion_geometry import ContourSet
from motion_regularize import separate
from motion_select import native
from motion_study import BINARY,Batch,predict
from outline import set_origin
from prepare import digest,render
from quality import SIZES,compare
from study import score
from weight import actual_master,master_files


def load(root,part,method):
    rows,file=(motion_external.traced if part in motion_external.NAMES else traced)(root,part)
    train=read(root/"noto/train/manifest.json")["rows"]
    if ({q["codepoint"] for q in train}&{q["codepoint"] for q in rows} or
        {q["radical"] for q in train}&{q["radical"] for q in rows}):
        raise ValueError("overlapping training characters")
    f,gids=load_face(file,range(len(rows)))
    batch=Batch.from_faces(f,gids)
    spec={"font":digest(file),"inputs":len(batch.inputs),"networks":{}}
    if method=="linear":
        from motion_ridge import predict as control
        spec["networks"]["linear"]=digest(root/FOLDER/"control.npy")
        return rows,batch,control(root,batch.inputs),spec
    spec["binary"]=digest(BINARY)
    preds=[]
    for k,epoch in MODELS.items():
        if k not in components(method):
            continue
        path=root/FOLDER/k/f"epoch-{epoch:03}.bpk"
        preds.append(predict(batch.inputs,path))
        spec["networks"][k]=digest(path)
    return rows,batch,np.mean(preds,axis=0),spec


def authored(root,part,method,workers,*,dest=None):
    start=monotonic()
    rows,batch,a,spec=load(root,part,method)
    ids=[row["id"] for row in rows]
    print("observed",part,len(rows),len(a),round(monotonic()-start,1),flush=True)
    out=root/FOLDER/"bench"/part/method if dest is None else dest
    out.mkdir(exist_ok=True,parents=True)
    file=out/"axis.otf"
    q=MIX.get(method)
    splits=list(separate(batch,a))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        records=list(pool.map(adapt,[(k,s,d) for k,(s,d) in zip(ids,splits,strict=True)],chunksize=4))
    print("weights",method,Counter(q["method"] for k,q,m in records),
          round(monotonic()-start,1),flush=True)
    def glyphs():
        for ident,(s,d),(k,q,m) in zip(ids,splits,records,strict=True):
            if ident!=k:
                raise ValueError("changed identity")
            yield ContourSet.read(native(s,d)[0]),m
    build(file,glyphs())
    spec.update(output=digest(file),mix=q)
    save_json(out/"trial.json",dict(data=spec,records=[dict(id=k,**v) for k,v,m in records]))
    return rows,ids,out,file


def old(root,part,w):
    d=root/"noto"
    if part=="test":
        name=read(d/"weights/selection.json")["weights"][str(w)]["method"]
        return read(d/f"weight-{w}/test/{name}.json")
    if part=="reserve":
        name=read(d/"interpolation/selection.json")["winner"]
        return read(d/f"interpolation/w{w}/{name}.json")
    return None


def replay(root,part,method,workers):
    """Recreate an earlier font from just the selected checkpoint."""
    import tempfile
    folder=root/FOLDER/"bench"/part/method
    prior=read(folder/"trial.json")
    with tempfile.TemporaryDirectory() as tmp:
        rows,ids,out,file=authored(root,part,method,workers,dest=Path(tmp))
        made=read(out/"trial.json")
        if (digest(file)!=digest(folder/"axis.otf") or digest(file)!=prior["data"]["output"]
            or not set(made["data"]["networks"].items())<=set(prior["data"]["networks"].items())
            or prior["data"]["font"]!=made["data"]["font"]):
            raise ValueError("model replay changed binary")
        print("reproduced",part,method,len(rows),digest(file),flush=True)
        save_json(folder/"replayed.json",made["data"])


def run(root,part,method,workers):
    cv2.setNumThreads(1)
    start=monotonic()
    rows,ids,out,file=authored(root,part,method,workers)
    f,idx=load_face(file,range(len(rows)))
    external=part in motion_external.NAMES
    sources=motion_external.paths(root,part) if external else master_files(root/"noto")|{600:SEMIBOLD}
    summary={}
    weights=(500,600,700) if external else (500,600) if part=="reserve" else (300,500,700)
    for w in weights:
        f.set_var_design_coords([w])
        over={s:[] for s in SIZES}
        ink={}
        for s in SIZES:
            set_origin(f,s)
            ink[s]=np.stack([render(f,k,s,over[s]) for k in idx])
        ref,clipped=(motion_external.images(sources[w],rows,SIZES) if external
                     else actual_master(sources[w],w,rows,SIZES))
        result=compare(ref,ink,over,ids)
        summary[str(w)]={"score":score(result),"passed":result["passed"],
                         "iou":result["sizes"]["128"]["iou"],"clips":sum(map(len,over.values()))}
        prior=old(root,part,w)
        if prior:
            if ids!=[q["id"] for q in prior["rows"]] or clipped!={int(k):v for k,v in prior["reference_overflow"].items()}:
                raise ValueError("unpaired accuracy report")
            a=np.array([q["pass"] for q in prior["rows"]],bool)
            b=np.array([q["pass"] for q in result["rows"]],bool)
            delta=np.array([v["128"]["iou"]-u["128"]["iou"] for u,v in zip(prior["rows"],result["rows"],strict=True)])
            summary[str(w)].update(previous=prior["passed"],reference=prior["sizes"]["128"]["iou"],
                    gains=int((~a&b).sum()),losses=int((a&~b).sum()),improved=int((delta>0).sum()))
        print(part,method,w,summary[str(w)],round(monotonic()-start,1),flush=True)
        save_json(out/f"w{w}.json",dict(result=result,target=digest(sources[w]),font=digest(file),
                                       reference_overflow=clipped))
    save_json(out/"summary.json",dict(weights=summary,rank=float(np.mean([x["score"] for x in summary.values()]))))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("validation","test","reserve",*motion_external.NAMES))
    p.add_argument("method",choices=[*MIX,"linear"])
    p.add_argument("--workers",type=int,default=2)
    p.add_argument("--replay",action="store_true")
    a=p.parse_args()
    (replay if a.replay else run)(a.root,a.part,a.method,a.workers)
