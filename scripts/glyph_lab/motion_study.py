"""Infer vector shifts on unseen regular masters, then measure real exported OTFs."""
import argparse
from dataclasses import dataclass
import io
from pathlib import Path
import subprocess
import tempfile
from time import monotonic

import cv2
import freetype as ft
import numpy as np

from comparison import read
from metrics import save_json
from motion_data import FOLDER,WEIGHTS,WIDTH,SOURCE,curves,describe,features
from outline import compile_otf,set_origin
from prepare import ROOT,digest,render
from quality import SIZES,compare
from weight import master_files,actual_master

BINARY=ROOT/"target/release/examples/glyph_motion"
FACTORS=np.array([8.,11.,32.])
OPTIONS=("--no-simplify",)
MID=128
PROFILES={"raw":0.,"firm":.38,"linked":1.,"smooth":2.5}


def predict(x,weights,*,binary=BINARY,device="wgpu"):
    if x.ndim!=2 or x.shape[1]!=WIDTH or x.dtype!=np.uint8 or not len(x):
        raise ValueError("invalid correspondence descriptors")
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp)
        x.tofile(d/"batch")
        training=read(weights.parent/"training.json")
        spec=training[int(weights.stem.split("-")[-1])-1]
        flags=["--spatial"] if spec.get("spatial") else []
        subprocess.run([binary,"--initial",weights,"--input",d/"batch",
                        "--out",d/"out","--device",device,"--batch","2048",*flags],check=True)
        y=np.fromfile(d/"out","<f4").reshape(len(x),3,2)
        if not np.isfinite(y).all():
            raise ValueError("invalid motion")
        return y*FACTORS[None,:,None]


def canonical(contours):
    """Match the training winding, applying the same reversal to holes."""
    def area(t):
        _,p=t
        x,y=p.T
        return np.diff(x,append=x[0])@(y+np.roll(y,-1))
    if area(max(contours,key=lambda pair:abs(area(pair))))>=0:
        return contours
    return [(np.roll(t[::-1],1),np.roll(p[::-1],1,axis=0)) for t,p in contours]


def coord(q):
    return f"{q[0]*10:.4f} {(1000-q[1])*10:.4f}"


def path(loop,xy):
    tags,_=loop
    if not len(xy) or tags[0]!=1:
        raise ValueError("missing contour start")
    x=np.concatenate((xy,xy[:1]))
    code=["M"+coord(x[0])]
    j=1
    while j<len(tags):
        if tags[j]==1:
            code.append("L"+coord(x[j]))
            j+=1
        else:
            if j+2>len(tags) or tags[j+1]!=2:
                raise ValueError("bad control handles")
            code.append("C"+" ".join(coord(q) for q in x[j:j+3]))
            j+=3
    return "".join(code)+"Z"


def regularize(a,d,amount):
    """Solve for local movement with a high cost on relative drift of close points."""
    if amount<=0:
        return d
    n=len(a)
    z=np.roll(a,-1,axis=0)-a
    length=np.linalg.norm(z,axis=1)
    deriv=np.eye(n)-np.roll(np.eye(n),1,axis=1)
    penalty=amount*(20./np.maximum(1.,length))**1.6
    system=np.eye(n)+(deriv.T*penalty)@deriv
    return np.linalg.solve(system,d)


def moved(loop,shifts,amount,blend=1.):
    tags,p=loop
    ids=np.flatnonzero(tags==1)
    if shifts.shape!=(len(ids),2):
        raise ValueError("wrong displacement topology")
    # Attach Bézier handles to their respective endpoint.
    prev=(np.arange(len(p))[:,None]-ids[None,:])%len(p)
    k=prev.argmin(1)
    k=(k+(prev.min(1)==2))%len(ids)
    delta=regularize(p[ids],shifts,amount)*blend
    return p+delta[k]


@dataclass
class Batch:
    contours:list
    counts:list
    inputs:np.ndarray

    @classmethod
    def from_faces(cls,face,gids):
        flat=[]
        features_all=[]
        counts=[]
        for gid in gids:
            records=canonical(curves(face,gid))
            flat.extend(records)
            counts.append(len(records))
            points,g,_=describe(records)
            set_origin(face,SOURCE)
            bitmap=render(face,gid,SOURCE,[])
            features_all.append(features(bitmap,points[::4],g[::4]))
        return cls(flat,counts,np.vstack(features_all))

    def separate(self,delta):
        keep=np.cumsum([np.count_nonzero(t==1) for t,p in self.contours])
        if keep[-1]!=len(delta):
            raise ValueError("missing on-curve estimate")
        return np.split(delta,keep[:-1])

    def paths(self,delta,profile="raw",blend=1.):
        chunks=self.separate(delta)
        result=[]
        cursor=0
        for n in self.counts:
            outline=[]
            for loop,move in zip(self.contours[cursor:cursor+n],chunks[cursor:cursor+n],strict=True):
                outline.append(path(loop,moved(loop,move,PROFILES[profile],blend)))
            result.append("".join(outline))
            cursor+=n
        return result


def load(root,part,limit=None):
    if part not in ("test","validation"):
        raise ValueError("use a held-out partition")
    folder=root/"noto"
    files=master_files(folder)
    rows=read(folder/part/"manifest.json")["rows"][:limit]
    f=ft.Face(str(files[400]))
    return rows,Batch.from_faces(f,[f.get_char_index(r["codepoint"]) for r in rows])


def measurements(paths,ref,ids,sizes,*,save=None,options=OPTIONS):
    tiles,size,clip=compile_otf(dict(paths=paths,side=1000),sizes,font_args=options,font_output=save)
    result=compare(ref,tiles,clip,ids)
    result["bytes"]=size
    return result


def run(root,section,epochs,profiles,part,limit=None):
    cv2.setNumThreads(1)
    start=monotonic()
    folder=root/FOLDER/section
    out=folder/f"processed-{part}-{limit or 0}"
    out.mkdir(exist_ok=True)
    files=master_files(root/"noto")
    rows,batch=load(root,part,limit)
    ids=[r["id"] for r in rows]
    print("batch",len(rows),len(batch.inputs),round(monotonic()-start,1),flush=True)
    sizes=(MID,)
    refs={w:actual_master(files[w],w,rows,sizes)[0] for w in (400,*WEIGHTS)}
    zero=np.zeros((len(batch.inputs),2))
    plain=batch.paths(zero)
    for w,ref in refs.items():
        scores=measurements(plain,ref,ids,sizes)
        print("regular",w,round(scores["sizes"]["128"]["iou"],6),scores["passed"],flush=True)
        save_json(out/f"regular-{w}.json",scores)
    src=read(root/FOLDER/"fit-16384/manifest.json")
    if src["fonts"]!={str(w):digest(p) for w,p in files.items()}:
        raise ValueError("different masters")
    for epoch in epochs:
        weight=folder/f"epoch-{epoch:03}.bpk"
        dest=out/f"pred-{epoch:03}.npy"
        spec={"model":digest(weight),"source":digest(root/"noto"/part/"manifest.json"),
            "binary":digest(BINARY),"side":SOURCE,"n":len(ids)}
        if not dest.exists():
            deltas=predict(batch.inputs,weight)
            np.save(dest,deltas)
            save_json(dest.with_suffix(".json"),dict(config=spec,output=digest(dest)))
        cert=read(dest.with_suffix(".json"))
        if cert!={"config":spec,"output":digest(dest)}:
            raise ValueError("stale predictions")
        deltas=np.load(dest,allow_pickle=False)
        for profile in profiles:
            for i,w in enumerate(WEIGHTS):
                paths=batch.paths(deltas[:,i,:],profile)
                data=measurements(paths,refs[w],ids,sizes)
                v=data["sizes"]["128"]
                print(part,epoch,profile,w,round(v["iou"],6),data["passed"],v["lost"],
                        v["overflow"],round(monotonic()-start,1),flush=True)
                save_json(out/f"{epoch}-{profile}-{w}.json",dict(spec=spec,metrics=data))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("part",choices=("validation","test"))
    p.add_argument("epochs",nargs="+",type=int)
    p.add_argument("--profiles",nargs="+",choices=list(PROFILES),default=["raw","linked"])
    p.add_argument("--limit",type=int)
    a=p.parse_args()
    run(a.root,a.section,a.epochs,a.profiles,a.part,a.limit)
