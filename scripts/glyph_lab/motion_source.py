"""Predict all displacements from a raster-recovered font, never an original GJ vector."""
import argparse
from pathlib import Path
from time import monotonic
import cv2
import numpy as np

from comparison import read
from metrics import save_json
from motion_cases import load_face
from motion_data import FOLDER
from motion_study import BINARY,Batch,predict
from prepare import digest

CHUNK=96
SOURCE="vertex13"


def geometry(root):
    folder=root/("proof-"+SOURCE)
    file=folder/"gj-local-preview.otf"
    plan=read(folder/"manifest.json")
    order=read(root/"gj/manifest.json")["rows"]
    if (plan["glyphs"]!=len(order) or plan["mapping"]!=digest(folder/"mapping.csv")
            or plan["mode"]!="thirteen-images" or plan["canvas_inputs"]):
        raise ValueError("incompatible recovered master")
    import csv
    with (folder/"mapping.csv").open(encoding="utf-8",newline="") as stream:
        slots=[(row["id"].lower(),int(row["local_pua"].removeprefix("U+"),16)) for row in csv.DictReader(stream)]
    if slots!=[(row["id"],0xf0000+i) for i,row in enumerate(order)]:
        raise ValueError("mismatched PUA")
    if digest(file)!=plan["font"]:
        raise ValueError("different regular font")
    return file,[row["id"] for row in order]


def build(root,section,epoch):
    cv2.setNumThreads(1)
    start=monotonic()
    src,ids=geometry(root)
    scope=root/FOLDER/section
    model=scope/f"epoch-{epoch:03}.bpk"
    out=scope/f"{SOURCE}-{epoch:03}"
    out.mkdir(exist_ok=True)
    config=dict(model=digest(model),renderer=digest(BINARY),font=digest(src),
                order=digest(root/"gj/manifest.json"),batch=CHUNK)
    f,gids=load_face(src,range(len(ids)))
    files={}
    for j in range(0,len(ids),CHUNK):
        file=out/f"frame-{j:04}.npz"
        meta=file.with_suffix(".json")
        if not meta.exists():
            subset=gids[j:j+CHUNK]
            batch=Batch.from_faces(f,subset)
            estimates=predict(batch.inputs,model)
            tags=[t for t,p in batch.contours]
            points=[p for t,p in batch.contours]
            if len(subset)!=len(batch.counts):
                raise ValueError("lost a glyph")
            with file.with_suffix(".tmp").open("wb") as dest:
                np.savez(dest,positions=np.vstack(points),tags=np.concatenate(tags),
                         sizes=np.array(list(map(len,tags))),counts=np.array(batch.counts),
                         prediction=estimates.astype(np.float32))
            file.with_suffix(".tmp").replace(file)
            save_json(meta,dict(spec=config,offset=j,sha=digest(file)))
        token=digest(file)
        if read(meta)!=dict(spec=config,offset=j,sha=token):
            raise ValueError("changed geometry")
        files[file.name]=token
        print(section,epoch,j+min(len(ids)-j,CHUNK),round(monotonic()-start,1),flush=True)
    save_json(out/"manifest.json",dict(config=config,ids=ids,files=files))


def samples(root,section,epoch):
    scope=root/FOLDER/section
    model=scope/f"epoch-{epoch:03}.bpk"
    folder=scope/f"{SOURCE}-{epoch:03}"
    src,ids=geometry(root)
    d=read(folder/"manifest.json")
    if d["ids"]!=ids or d["config"]["font"]!=digest(src) or d["config"]["model"]!=digest(model):
        raise ValueError("different master or learner")
    count=0
    for key,token in sorted(d["files"].items()):
        path=folder/key
        if key!=f"frame-{count:04}.npz" or digest(path)!=token:
            raise ValueError("wrong correspondence order")
        with np.load(path,allow_pickle=False) as z:
            idx=np.cumsum(z["sizes"])[:-1]
            t=np.split(z["tags"],idx)
            p=np.split(z["positions"],idx)
            offsets=np.cumsum(z["counts"])[:-1]
            estimates=np.split(z["prediction"].astype(float),
                np.cumsum([np.count_nonzero(q==1) for q in t])[:-1])
            if len(t)!=len(estimates):
                raise ValueError("missing estimates")
            for a,b in zip([0,*offsets],[*offsets,len(t)],strict=True):
                contours=list(zip(t[a:b],p[a:b],strict=True))
                yield ids[count],contours,np.concatenate(estimates[a:b])
                count+=1
    if count!=len(ids):
        raise ValueError("missing batch")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    args=p.parse_args()
    build(args.root,args.section,args.epoch)
