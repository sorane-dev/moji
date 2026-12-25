"""Obtain displacement labels from a variable CFF2, including changed intersections.

The variable font has overlapping parts. Keep only points on or very near
a visible edge in Regular. The target weights do not determine visibility.
A conventional static Noto cut remains the reference at evaluation time.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from time import monotonic
import cv2
import freetype as ft
import numpy as np

from comparison import read
from metrics import save_json
from motion_data import FOLDER,SOURCE,WEIGHTS,WIDTH,anchors,curves,describe,features
from outline import set_origin
from prepare import digest,render,split

VF="NotoSerifCJKjp-VF.otf"
SOURCE_SHA="2c13a0a124dfefcb02f93c30fa0d593aff473261bcffbc0f67d6c723a5e0a739"
LICENSE_SHA="6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2"
SEED=96254
SPAN=48


@lru_cache(None)
def masters(path):
    cv2.setNumThreads(1)
    fs={}
    for w in (400,*WEIGHTS):
        face=ft.Face(str(path))
        if face.family_name!=b"Noto Serif CJK JP" or face.units_per_EM!=1000:
            raise ValueError("unexpected variable master")
        face.set_var_design_coords([w])
        if face.get_var_design_coords()!=(float(w),):
            raise ValueError("unavailable design coordinate")
        fs[w]=face
    return fs


def at(contours,source):
    out=[]
    for (t,p),(u,q) in zip(contours,source,strict=True):
        if not np.array_equal(t,u):
            return None
        out.append(anchors(t,p)[2].reshape(-1,2))
    return np.concatenate(out)


def cut(ink,points):
    """Allow smooth edges, serifs and sharp corners, omit internal contours."""
    grid=points.astype(np.float32)[:,None,:]*(SOURCE/1000.)-.5
    kernel=np.ones((3,3),np.uint8)
    return ((cv2.remap(cv2.erode(ink,kernel),grid,None,cv2.INTER_LINEAR).ravel()<157)&
            (cv2.remap(cv2.dilate(ink,kernel),grid,None,cv2.INTER_LINEAR).ravel()>98))


def labels(p,src,target):
    y=np.zeros((len(p),2*len(WEIGHTS)),np.uint8)
    for j,w in enumerate(WEIGHTS):
        pos=at(target[w],src)
        if pos is None:
            continue
        m=np.rint(pos-p)
        use=np.max(abs(m),axis=1)<=127
        y[use,2*j:2*j+2]=(128+m[use]).astype(np.uint8)
    return y


def training(fs,cp,rng):
    gid=fs[400].get_char_index(cp)
    if not gid:
        raise ValueError("missing source glyph")
    src=curves(fs[400],gid)
    dst={w:curves(fs[w],gid) for w in WEIGHTS}
    p,guide,_=describe(src)
    targets=labels(p,src,dst)
    set_origin(fs[400],SOURCE)
    ink=render(fs[400],gid,SOURCE,[])
    use=cut(ink,p) & ((guide[:,10]>128)|(rng.random(len(p))<.31)) & (targets!=0).any(1)
    if not np.any(use):
        return np.empty((0,WIDTH),np.uint8),np.empty((0,6),np.uint8)
    return features(ink,p[use],guide[use]),targets[use]


def group(task):
    file,seed,items=task
    fs=masters(file)
    rng=np.random.default_rng(seed)
    data=[training(fs,k,rng) for k in items]
    return [len(a) for a,b in data],np.vstack([a for a,b in data]),np.vstack([b for a,b in data])


def checked(root,limit):
    source=root/"noto/train/manifest.json"
    rows=read(source)["rows"][:limit]
    ids={q["codepoint"] for q in rows}
    if not ids or len(ids)!=len(rows) or any(split(q["radical"])!="train" for q in rows):
        raise ValueError("invalid training subset")
    for p in ("validation/manifest.json","test/manifest.json","interpolation/selection.json"):
        f=root/"noto"/p
        if f.exists() and ids & {q["codepoint"] for q in read(f)["rows"]}:
            raise ValueError("an evaluation point is present")
    file=root/FOLDER/"teacher"/VF
    if digest(file)!=SOURCE_SHA or digest(file.parent/"LICENSE")!=LICENSE_SHA:
        raise ValueError("check pinned teacher and license")
    return rows,source,file


def pack(dest,source,nrows,tasks,worker,config,workers,*,teacher_sha=SOURCE_SHA):
    dest.mkdir(parents=True)
    start=monotonic()
    counts=np.zeros(3,np.int64)
    n=0
    offsets=[0]
    with (dest/"inputs.raw").open("xb") as x,(dest/"labels.raw").open("xb") as y, ProcessPoolExecutor(max_workers=workers) as pool:
        for sizes,a,b in pool.map(worker,tasks):
            if a.shape!=(sum(sizes),WIDTH) or b.shape!=(sum(sizes),6) or a.dtype!=np.uint8 or b.dtype!=np.uint8:
                raise ValueError("wrong training tensor")
            a.tofile(x)
            b.tofile(y)
            counts+=(b[:,::2]!=0).sum(0)
            for size in sizes:
                offsets.append(offsets[-1]+size)
            n+=len(b)
            if (len(offsets)-1)%960==0 or len(offsets)-1==nrows:
                print(dest.name,len(offsets)-1,n,counts.tolist(),round(monotonic()-start,2),flush=True)
    if offsets[-1]!=n or len(offsets)!=nrows+1 or not n:
        raise ValueError("missing examples")
    save_json(dest/"manifest.json",dict(**config,teacher=teacher_sha,
        source=digest(source),width=WIDTH,weights=list(WEIGHTS),seed=SEED,span=SPAN,
        offsets=offsets,rows=nrows,samples=n,valid=counts.tolist(),
        data=digest(dest/"inputs.raw"),labels=digest(dest/"labels.raw")))


def run(root,limit,workers):
    rows,source,file=checked(root,limit)
    tasks=[(file,SEED+i,[q["codepoint"] for q in rows[i:i+SPAN]]) for i in range(0,len(rows),SPAN)]
    pack(root/FOLDER/f"visible-{len(rows)}",source,len(rows),tasks,group,dict(via="visible"),workers)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--limit",type=int,default=16384)
    p.add_argument("--workers",type=int,default=3)
    a=p.parse_args()
    run(a.root,a.limit,a.workers)
