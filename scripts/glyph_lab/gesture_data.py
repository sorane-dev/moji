"""Recover a pen family and curvature from a guide and a missing stroke.

Only the two chord endpoints survive the synthetic flattening. The target
tag, original handle and original rendering are absent from model inputs.
Keep naturally straight controls and group related GJ identities across
cross-fitting folds. A P1 flag on GJ is a query, never a training answer.
"""
import argparse
import math
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from metrics import save_json
from omission_data import FOLDS,indices
from outline import compile_otf
from prepare import ROOT,digest
from scale_data import teach
from scipy.ndimage import map_coordinates
from terminal_data import source

GROUP="gesture"
PARTS=("train","validation","test","confirm","reserve512","peer","gj")
TAGS=("line","1:0:8","1:7:8","2:7:8","2:0:7","2:22:4","2:7:0","2:22:7","2:32:7","2:7:4","2:0:0","2:32:8","2:0:8")
SIZES=(128,256)
SIDE=48
BLOCK=120
CAP=3
SEED=105857
# Maximum distance between an inferred handle and the chord, in chord units.
BEND=.66


def descriptor(pen):
    fields=pen.split(":")
    kind=int(fields[0])%100
    if kind not in (1,2) or len(fields)!=3+2*(kind+1):
        return None
    x,y,*mid,a,b=map(float,fields[3:])
    length=math.hypot(a-x,b-y)
    if length<3 or min(x,y,a,b)<0 or max(x,y,a,b)>200:
        return None
    angle=math.degrees(math.atan2(abs(b-y),abs(a-x)))
    near=min(angle,90-angle)
    if length>=25 and not (1.25<=near<=13.5):
        return None
    family=":".join([str(kind),*fields[1:3]])
    tag=(TAGS.index(family) if family in TAGS else 0 if kind==1 else -1)
    if tag<0:
        return None
    u=(a-x)/length
    v=(b-y)/length
    fraction=.5
    bend=0.
    if kind==2:
        dx,dy=mid[0]-x,mid[1]-y
        fraction=(dx*u+dy*v)/length
        bend=(dy*u-dx*v)/length
        if not .02<=fraction<=.98 or abs(bend)>BEND:
            return None
    flag=0
    if kind==1 and length<15 and tag==0:
        flag=1
    elif kind==1 and length>=25 and 2.5<=near<=11:
        flag=2
    # The conditioning features have no family or curvature information.
    return (x,y,a,b),tag,fraction,bend,flag


def settings(root,part):
    return {"source":digest(root/part/"manifest.json"),"part":part,
        "folds":digest(root/"omission/data.json"),"tags":list(TAGS),"grids":list(SIZES),
        "side":SIDE,"cap":CAP,"seed":SEED,"bend":BEND,"schema":1,
        "compiler":digest(ROOT/"target/release/examples/glyph_lab_otf")}


def examples(root,part,rows,lines):
    rng=np.random.default_rng(SEED+PARTS.index(part))
    assignment=None
    if part=="gj":
        doc=read(root/"omission/data.json")
        indices(doc,0)
        assignment=doc["fold"]
        if len(assignment)!=len(rows):
            raise ValueError("wrong cross-fitting population")
    for gid,(row,program) in enumerate(zip(rows,lines,strict=True)):
        pens=program.split("$")
        if len(pens)<2 or row.get("cursive"):
            continue
        accepted=[]
        for j,pen in enumerate(pens):
            value=descriptor(pen)
            if value is None:
                continue
            xy,tag,t,bend,flag=value
            fold=-1
            if part=="gj":
                fold=assignment[gid]
            elif part=="peer":
                fold=-2 if row["partition"]=="cal" else -3
            accepted.append([gid,j,fold,*xy,tag,t,bend,flag])
        if part=="train" and len(accepted)>CAP:
            accepted=[accepted[k] for k in sorted(rng.choice(len(accepted),CAP,replace=False))]
        yield from accepted


def patch(data,xy):
    """Two oriented crops and two endpoint landmarks per sampling level."""
    start=xy[:,:2]
    end=xy[:,2:]
    delta=end-start
    length=np.linalg.norm(delta,axis=1)
    unit=delta/length[:,None]
    perpendicular=unit[:,::-1]*[-1,1]
    center=(start+end)*.5
    q=(np.arange(SIDE,dtype=np.float32)+.5-SIDE/2)/SIDE
    width=np.maximum(30.,length+18.)
    height=np.clip(22.+length*.60,26.,62.)
    along=q[None,:]*width[:,None]
    across=q[None,:]*height[:,None]
    points=(center[:,None,None,:]+along[:,None,:,None]*unit[:,None,None,:]+
        across[:,:,None,None]*perpendicular[:,None,None,:])
    result=[]
    n=len(xy)
    for size in SIZES:
        local=points*size/200.-.5
        grid=np.stack([np.broadcast_to(np.arange(n)[:,None,None],local.shape[:-1]),
            local[:,:,:,1],local[:,:,:,0]])
        def sample(raw,grid=grid):
            return map_coordinates(raw,grid,order=1,prefilter=False,mode="constant")
        context,reference=(sample(source) for source in data[size])
        # A marked start, middle and end make physical length and handedness
        # identifiable even if the glyph is cropped to a tiny dot.
        distances=abs(along)-length[:,None]/2
        radius=np.hypot(np.maximum(0.,distances)[:,None,:],across[:,:,None])
        line=np.rint(255*np.clip(2.25-radius,0.,1.)).astype(np.uint8)
        angle=np.empty_like(context)
        angle[:,:,:SIDE//2]=np.rint(127.5*(unit[:,0]+1.))[:,None,None]
        angle[:,:,SIDE//2:]=np.rint(127.5*(unit[:,1]+1.))[:,None,None]
        result.extend([line,angle,context,reference])
    return np.stack(result,1)


def prepare(root,part):
    start=monotonic()
    rows,lines,deps,font=source(root,part)
    folder=root/GROUP/part
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/"patches.raw"
    if path.exists():
        raise FileExistsError(path)
    meta=np.array(list(examples(root,part,rows,lines)),np.float64)
    counts=Counter(meta[:,7].astype(int))
    print(part,len(meta),counts,flush=True)
    valid=np.ones(len(meta),bool)
    with path.with_suffix(".tmp").open("wb") as f:
        for j in range(0,len(meta),BLOCK):
            group=meta[j:j+BLOCK]
            rest=[]
            ids=group[:,0].astype(int)
            for row in group:
                i,k=map(int,row[:2])
                pens=lines[i].split("$")
                del pens[k]
                rest.append("$".join(pens))
            context,_,outside=compile_otf({"glyphs":rest,"dependencies":deps,"weight":400},SIZES)
            guides=Master(font,[rows[i] for i in ids])
            data={s:(context[s],teach(guides,s)) for s in SIZES}
            for overflow in outside.values():
                for gid in overflow:
                    valid[j+gid-1]=False
            patch(data,group[:,3:7].astype(np.float32)).tofile(f)
            if not j%(BLOCK*24) or j+len(group)>=len(meta):
                print(part,j+len(group),len(meta),round(monotonic()-start,1),flush=True)
    path.with_suffix(".tmp").replace(path)
    labels=folder/"labels.npz"
    np.savez(labels,examples=meta,eligible=valid)
    save_json(folder/"data.json",{"settings":settings(root,part),"patches":digest(path),
        "labels":digest(labels),"total":len(meta),"valid":int(valid.sum()),"ids":[r["id"] for r in rows]})


def read_data(root,part):
    folder=root/GROUP/part
    metadata=read(folder/"data.json")
    labels=folder/"labels.npz"
    path=folder/"patches.raw"
    n=metadata["total"]
    if (metadata["settings"]!=settings(root,part) or metadata["patches"]!=digest(path) or
            metadata["labels"]!=digest(labels) or path.stat().st_size!=n*8*SIDE*SIDE):
        raise ValueError("gesture table drift")
    with np.load(labels,allow_pickle=False) as z:
        data,valid=z["examples"],z["eligible"]
    if data.shape!=(n,11) or valid.shape!=(n,) or not np.isfinite(data).all():
        raise ValueError("unexpected masked stroke table")
    return np.memmap(path,np.uint8,"r",shape=(n,8,SIDE,SIDE)),data,valid,metadata["ids"]


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=PARTS)
    a=p.parse_args()
    for part in a.parts:
        prepare(a.root,part)
