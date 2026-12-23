"""Calibrate common offsets, then check outline geometry on a weight grid.

A rejected master's displacement is never exported. Fall back toward the
original curve positions for the *whole* family to maintain a shared path.
The held-out Noto score and measurements on the local GJ proof remain separate.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from metrics import save_json
from motion_data import FOLDER
from motion_font import build
from motion_geometry import ASCENT,UPEM,ContourSet,proposals,quantize
from motion_regularize import CONFIG
from motion_source import SOURCE,samples
from outline_health import valid
from prepare import digest

ATTEMPTS=(("aligned",1.),("close",1.),("wide",1.),("protected",1.),
          ("close",.88),("protected",.86),("protected",.70),("protected",.52),
          ("protected",.35),("protected",.24),("protected",.14),("protected",.06))
STEPS=(700,300,500,350,450,600)


def native(loops,delta):
    """Restore the original start point and winding after inference."""
    def flip(a):
        return np.roll(a[::-1],1,axis=0)
    chunks=np.split(delta,np.cumsum([np.count_nonzero(t==1) for t,p in loops])[:-1])
    return [(flip(t),flip(p)) for t,p in loops],np.concatenate([flip(row) for row in chunks])


def scaled(moves,w):
    if not 300<=w<=700:
        raise ValueError("weight outside range")
    if w<=400:
        raw=moves[:,0]*((400.-w)/100)
    elif w<=500:
        raw=moves[:,1]*((w-400.)/100)
    else:
        raw=moves[:,1]*((700.-w)/200)+moves[:,2]*((w-500.)/200)
    return np.rint(raw).astype(np.int64)


def integral(item,pos):
    """Signed ink area via the same sampled rings at every location."""
    rings=item.trace(pos).rings(12)
    area=0.
    for ring in rings:
        x,y=ring.T
        area+=(x-np.roll(x,-1))@(y+np.roll(y,-1))
    return abs(area)*.5


def measure(item,moves,steps=STEPS):
    base=integral(item,item.base)
    if base<=0:
        raise ValueError("empty reference")
    ratio={400:1.}
    peak=0.
    for weight in steps:
        new=item.base+item.extend(scaled(moves,weight))
        if new[:,0].min()<0 or new[:,0].max()>UPEM or new[:,1].min()<ASCENT-UPEM or new[:,1].max()>ASCENT:
            return "box",{}
        guard=item.health(new,24)
        if not valid(guard):
            return next(k for k in ("open","degenerate","curves","self","pairs","winding") if guard.get(k)),{}
        ratio[weight]=integral(item,new)/base
        peak=max(peak,float(item.skew(new).max(initial=0)))
    if any(b<=a for a,b in zip([ratio[w] for w in sorted(ratio)[:-1]],
                                 [ratio[w] for w in sorted(ratio)[1:]],strict=True)):
        return "area",{}
    return None,dict(peak=peak,area={str(w):v for w,v in ratio.items()})


def select(row,*,recipe=ATTEMPTS,steps=STEPS):
    key,loops,pred=row
    loops,pred=native(loops,pred)
    item=ContourSet.read(loops)
    seen={}
    rejected=[]
    for profile,amount in recipe:
        if profile not in seen:
            seen[profile]=proposals(loops,pred,profile)
        moves=quantize(seen[profile],amount)
        reason,info=measure(item,moves,steps)
        if reason is None:
            return key,dict(method=profile,amount=amount,failed=rejected,**info),moves
        rejected.append(reason)
    return key,dict(method="unchanged",amount=0.,failed=rejected),quantize(pred,0.)


def unpack(folder,keys):
    d=read(folder/"index.json")
    if d["ids"]!=keys or digest(folder/"deltas.npz")!=d["sha"]:
        raise ValueError("different offsets or order")
    with np.load(folder/"deltas.npz",allow_pickle=False) as z:
        return np.split(z["moves"],z["cuts"])


def write(root,folder,section,epoch):
    data=read(folder/"index.json")
    keys=data["ids"]
    moves=unpack(folder,keys)
    def entries():
        for k,(key,loops,pred) in enumerate(islice(samples(root,section,epoch),len(keys))):
            if keys[k]!=key:
                raise ValueError("wrong master")
            regular,_=native(loops,pred)
            yield ContourSet.read(regular),moves[k]
    file=folder/"MojiOutlineStudy-VF.otf"
    start=monotonic()
    if build(file,entries())!=len(keys):
        raise ValueError("incomplete export")
    print("built",file,file.stat().st_size,round(monotonic()-start,1),flush=True)
    save_json(folder/"font.json",dict(recipe=digest(folder/"index.json"),font=digest(file)))


def store(folder,records,settings):
    keys=[k for k,r,v in records]
    if any(row.get("id",key)!=key for key,row,_ in records):
        raise ValueError("mismatched stored glyph")
    changes=[v for k,r,v in records]
    file=folder/"deltas.npz"
    tmp=file.with_suffix(".tmp")
    with tmp.open("wb") as f:
        np.savez_compressed(f,moves=np.concatenate(changes),cuts=np.cumsum(list(map(len,changes)))[:-1])
    tmp.replace(file)
    save_json(folder/"index.json",dict(settings=settings,ids=keys,sha=digest(file),
                records=[dict(r,id=k) for k,r,v in records]))


def run(root,section,epoch,label,limit,workers):
    start=monotonic()
    folder=root/FOLDER/label
    folder.mkdir(exist_ok=True)
    source=root/FOLDER/section/f"{SOURCE}-{epoch:03}/manifest.json"
    stamp=dict(source=digest(source),section=section,epoch=epoch,limit=limit,
              steps=list(STEPS),recipe=[[p,w] for p,w in ATTEMPTS],
              constraints={name:vars(p) for name,p in CONFIG.items()})
    if not (folder/"index.json").exists():
        records=[]
        work=islice(samples(root,section,epoch),limit)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for k,row in enumerate(pool.map(select,work,chunksize=12),1):
                records.append(row)
                if k%192==0:
                    print(k,dict(Counter(v["method"] for _,v,_ in records)),round(monotonic()-start,1),flush=True)
        store(folder,records,stamp)
    index=read(folder/"index.json")
    if index["settings"]!=stamp:
        raise ValueError("different parameter set")
    print(label,len(index["ids"]),Counter(q["method"] for q in index["records"]),
          Counter(q["amount"] for q in index["records"]),round(monotonic()-start,1),flush=True)
    if not (folder/"font.json").exists():
        write(root,folder,section,epoch)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("label")
    p.add_argument("--limit",type=int)
    p.add_argument("--workers",type=int,default=3)
    a=p.parse_args()
    run(a.root,a.section,a.epoch,a.label,a.limit,a.workers)
