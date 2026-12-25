"""Retrieve complete stroke groups from matched MJ images and expanded KAGE.

Each candidate band is separable from the rest of the drawing in the donor
and the query. Only the training partition contributes labels. Original GJ
components are indivisible and selection never uses an ID as a feature.
"""
import argparse
from pathlib import Path
import json
import numpy as np
import cv2
from highres import images
from metrics import save_json
from prepare import digest
from terminal_data import source

GROUP="bands"
MIN=23.
MAX=80.
GRID=(24,16)
RECIPE=1


def bounds(pen, deps, depth=0):
    t=pen.split(":")
    if depth>12:
        raise ValueError("reference cycle")
    if int(t[0])==99:
        name=t[7]
        if name not in deps or any(float(t[k]) for k in (1,2)):
            return (0.,0.,200.,200.)
        x,y,u,v=map(float,t[3:7])
        box=[bounds(stroke,deps,depth+1) for stroke in deps[name].split("$")]
        return (x+(u-x)*min(a for a,_,_,_ in box)/200,
                y+(v-y)*min(b for _,b,_,_ in box)/200,
                x+(u-x)*max(a for _,_,a,_ in box)/200,
                y+(v-y)*max(b for _,_,_,b in box)/200)
    if len(t)<7 or len(t)%2!=1 or int(t[0])%100 not in (1,2,3,4,6,7):
        return (0.,0.,200.,200.)
    pts=list(map(float,t[3:]))
    return (min(pts[::2]),min(pts[1::2]),max(pts[::2]),max(pts[1::2]))


def splits(program,deps,*,tolerance=0.):
    lines=program.split("$")
    bb=[bounds(x,deps) for x in lines]
    if not 4<=len(bb)<=64:
        return
    for axis in (0,1):
        order=sorted(range(len(lines)),key=lambda j:bb[j][axis]+bb[j][axis+2])
        left=[bb[j][axis+2] for j in order]
        right=[bb[j][axis] for j in order]
        edge=float("inf")
        for j in reversed(range(len(lines))):
            edge=min(edge,right[j])
            right[j]=edge
        edge=-float("inf")
        for k in range(1,len(lines)):
            edge=max(edge,left[k-1])
            gap=right[k]-edge
            if gap < -tolerance:
                continue
            pos=(right[k]+edge)/2.
            for flip,idx,span in ((0,order[:k],pos),(1,order[k:],200-pos)):
                if (not MIN<=span<=MAX*2 or not 2<=len(idx)<=28
                    or any(lines[j].startswith("99:") for j in idx)):
                    continue
                yield dict(axis=axis,flip=flip,span=round(span,3),gap=round(gap,3),idx=sorted(idx))


def feature(raw,band):
    w,h=GRID
    a=raw.T if band["axis"]==0 else raw
    n=max(1,min(len(a),round(band["span"]*len(a)/200)))
    crop=a[-n:] if band["flip"] else a[:n]
    return cv2.resize(crop,(w,h),interpolation=cv2.INTER_AREA).reshape(-1)


def prepare(root):
    cv2.setNumThreads(1)
    folder=root/GROUP
    folder.mkdir(exist_ok=True)
    rows,lines,deps,_=source(root,"train")
    raw=images(root/"train","ref",128)
    if deps:
        raise ValueError("expanded training programs required")
    store=[]
    values=[]
    for i,p in enumerate(lines):
        for band in splits(p,{}):
            values.append(feature(raw[i],band))
            store.append(dict(master=i,**band))
    file=folder/"transfer.npz"
    np.savez(file,vectors=np.stack(values))
    save_json(folder/"dictionary.json",dict(config=config(root),table=store,features=digest(file)))
    print("donors",len(rows),len(store),flush=True)


def config(root):
    return {"train":digest(root/"train/manifest.json"),"program":digest(root/"train.json"),
        "grid":list(GRID),"span":[MIN,MAX*2],"version":RECIPE}


def unit(x):
    x=x.astype(np.float32)
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1.)


class Dictionary:
    def __init__(self,root):
        path=root/GROUP
        cv2.setNumThreads(1)
        data=json.loads((path/"dictionary.json").read_text())
        f=path/"transfer.npz"
        if data["config"]!=config(root) or data["features"]!=digest(f):
            raise ValueError("stale band dictionary")
        self.entries=data["table"]
        with np.load(f,allow_pickle=False) as z:
            features=z["vectors"]
        self.ids,self.prog,_,_=source(root,"train")
        self.groups={}
        for a in range(2):
            for d in range(2):
                idx=np.array([i for i,b in enumerate(self.entries) if (b["axis"],b["flip"])==(a,d)])
                spans=np.array([self.entries[j]["span"] for j in idx],dtype=np.float32)
                self.groups[a,d]=idx,spans,unit(features[idx])

    def search(self,requests,count=12):
        out=[None]*len(requests)
        for key,(indices,spans,table) in self.groups.items():
            rows=[j for j,(_,b) in enumerate(requests) if key==(b["axis"],b["flip"])]
            for start in range(0,len(rows),128):
                select=rows[start:start+128]
                q=unit(np.stack([feature(*requests[j]) for j in select]))
                sim=q@table.T
                for j,row in zip(select,sim,strict=True):
                    b=requests[j][1]
                    z=abs(np.log(spans/b["span"]))
                    value=row-.095*z-np.where(z>.32,2.,0)
                    n=min(count,len(indices))
                    top=np.argpartition(-value,n-1)[:n]
                    out[j]=[(int(indices[i]),float(row[i])) for i in sorted(top,key=lambda i:(-value[i],i))
                            if value[i]>0]
        return out


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    a=p.parse_args()
    prepare(a.root)
