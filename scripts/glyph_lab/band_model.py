"""Retrieval control on MJ glyphs disjoint by radical from all donors.

A known KAGE boundary is supplied for the control, but its drawing is hidden
during lookup. Measure both the full pair matching task and neighbourhood
retrieval in other characters. The latter excludes the original character.
"""
import argparse
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from band_dictionary import Dictionary,GROUP,feature,splits,unit
from comparison import read
from highres import images
from metrics import save_json
from prepare import ROOT,digest
from terminal_data import source

BINARY=ROOT/"target/release/examples/glyph_retrieval"
EMBED=128
K=12
MODELS=("band_dense","band_encoder")
MEASURES=("raw","drawn","reference","projected","combined","ensemble")


def infer(raw,model,*,conv=False,device="wgpu"):
    if raw.ndim!=2 or raw.shape[1]!=384 or raw.dtype!=np.uint8 or not len(raw):
        raise ValueError("incomplete band masks")
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp)
        raw.tofile(d/"data")
        subprocess.run([BINARY,"--initial",model,"--input",d/"data","--out",d/"out",
            "--device",device,"--batch","1024",*(["--conv"] if conv else [])],check=True)
        y=np.fromfile(d/"out","<f4").reshape(len(raw),EMBED)
        if not np.isfinite(y).all() or np.max(abs(np.linalg.norm(y,axis=1)-1))>.01:
            raise ValueError("unusable embedding")
    return y


class Model:
    def __init__(self,root,section,epoch):
        path=root/GROUP/section
        training=read(path/"training.json")
        if not 1<=epoch<=len(training) or training[epoch-1]["epoch"]!=epoch:
            raise ValueError("untrained checkpoint")
        self.path=path/f"epoch-{epoch:03}.bpk"
        self.out=path/f"check-{epoch:03}"
        self.out.mkdir(exist_ok=True)
        self.conv=training[epoch-1]["conv"]
        self.config={"run":training[epoch-1],"weights":digest(self.path),"binary":digest(BINARY)}
        folder=root/GROUP/"paired"
        info=read(folder/"data.json")
        if (info["parent"]!=digest(root/GROUP/"dictionary.json") or
            info["n"]!=training[epoch-1]["population"]):
            raise ValueError("unverified samples")
        views=[]
        for key in ("ref","src"):
            name=folder/f"{key}.raw"
            if info["outputs"][key]!=digest(name):
                raise ValueError("stale mask bank")
            views.append(np.fromfile(name,"uint8").reshape(info["n"],384))
        self.plain,self.style=[unit(v) for v in views]
        record=self.out/"donors.json"
        file=self.out/"donors.npz"
        cfg=dict(self.config,labels=digest(folder/"data.json"))
        if not record.exists():
            vectors=infer(np.vstack(views),self.path,conv=self.conv)
            np.savez(file,vectors=vectors)
            save_json(record,dict(config=cfg,data=digest(file)))
        if read(record)!=dict(config=cfg,data=digest(file)):
            raise ValueError("bank/checkpoint disagreement")
        with np.load(file,allow_pickle=False) as data:
            self.ref,self.drawn=np.split(data["vectors"],2)

    def lookup(self,net,requests,metrics=MEASURES):
        images=np.stack([feature(*x) for x in requests])
        a=unit(images)
        b=infer(images,self.path,conv=self.conv)
        data={label:[None]*len(requests) for label in metrics}
        for key,(idx,span,_) in net.groups.items():
            positions=[j for j,(_,d) in enumerate(requests) if key==(d["axis"],d["flip"])]
            if not positions:
                continue
            reference,style,learned,projected=(np.ascontiguousarray(x[idx].T) for x in (self.plain,self.style,self.ref,self.drawn))
            for start in range(0,len(positions),160):
                subset=positions[start:start+160]
                sa=a[subset]@reference
                sb=b[subset]@learned
                sc=b[subset]@projected
                values={"raw":sa,"reference":sb,"projected":sc,"combined":.55*sb+.45*sc,
                        "ensemble":.5*sa+.3*sb+.2*sc}
                if "drawn" in metrics:
                    values["drawn"]=a[subset]@style
                scale=np.array([requests[j][1]["span"] for j in subset],np.float32)
                z=abs(np.log(span[None,:]/scale[:,None]))
                charge=np.where(z>.32,3.,.095*z)
                for label in metrics:
                    v=values[label]-charge
                    top=np.argpartition(-v,K-1,axis=1)[:,:K]
                    scores=np.take_along_axis(v,top,axis=1)
                    order=np.argsort(-scores,axis=1,kind="stable")
                    top=np.take_along_axis(top,order,axis=1)
                    scores=np.take_along_axis(scores,order,axis=1)
                    for i,q in enumerate(subset):
                        data[label][q]=[(int(idx[k]),float(v[i,k]),float(sa[i,k])) for k in top[i] if v[i,k]>0]
        return data


def geometry(program,band):
    pens=program.split("$")
    tags=[]
    points=[]
    for j in band["idx"]:
        h,*cols=pens[j].split(":")
        xy=np.array(cols[2:],float).reshape(-1,2)
        axis=band["axis"]
        if band["flip"]:
            xy[:,axis]-=200.-band["span"]
        xy[:,axis]*=200./band["span"]
        pts=xy/200
        tags.append((int(h)%100,len(pts)))
        points.extend(pts)
    return tuple(tags),np.asarray(points)


def similarity(query,other):
    if query[0]!=other[0]:
        return False
    error=np.linalg.norm(query[1]-other[1],axis=1)
    return float(error.mean())<=.075 and float(error.max())<=.18


def evaluate(root,part,section,epoch):
    if part not in ("validation","test","confirm"):
        raise ValueError("known MJ test required")
    net=Dictionary(root)
    model=Model(root,section,epoch)
    rows,lines,deps,_=source(root,part)
    if set(x["id"] for x in rows)&set(x["id"] for x in net.ids):
        raise ValueError("training glyph leakage")
    raw=images(root/part,"ref",128)
    style=images(root/part,"src",128)
    rec=[(i,b) for i,prog in enumerate(lines) for b in splits(prog,deps)]
    # Compare the actual hidden Bunsen band to its source image. Same shape,
    # different typefaces, with the entire held-out set as the negative pool.
    views=[np.stack([feature(image[i],b) for i,b in rec]) for image in (raw,style)]
    actual=infer(np.vstack(views),model.path,conv=model.conv)
    b,c=np.split(actual,2)
    search=model.lookup(net,[(raw[i],band) for i,band in rec])
    @lru_cache(maxsize=None)
    def donor(index):
        row=net.entries[index]
        return geometry(net.prog[row["master"]],row)
    def paired(x,y):
        rank=[]
        for start in range(0,len(x),200):
            m=x[start:start+200]@y.T
            correct=m[np.arange(len(m)),start+np.arange(len(m))]
            rank.extend(np.count_nonzero(m>correct[:,None]+1.e-6,axis=1).tolist())
        return [sum(q<k for q in rank) for k in (1,3,K)]
    output={"n":len(rec),"glyphs":len(rows),"pair":{"raw":paired(*map(unit,views)),"trained":paired(b,c)},
            "top":{},"source":digest(root/part/"manifest.json"),"config":model.config}
    for label,pred in search.items():
        counts=defaultdict(int)
        for row,(i,band) in zip(pred,rec,strict=True):
            tag=geometry(lines[i],band)
            for pos,(index,_,_) in enumerate(row):
                if similarity(tag,donor(index)):
                    for k in (1,3,K):
                        counts[k]+=int(pos<k)
                    break
        output["top"][label]=[counts[k] for k in (1,3,K)]
    save_json(model.out/f"{part}.json",output)
    print(section,epoch,part,output["n"],output["pair"],output["top"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("model")
    p.add_argument("epoch",type=int)
    p.add_argument("part",choices=("validation","test","confirm"))
    a=p.parse_args()
    evaluate(a.root,a.part,a.model,a.epoch)
