"""Transfer variable-font supervision to points produced by actual tracing.

An intersection on the raster outline can come from two overlapping paths
in an unmerged CFF2. Match each incident edge separately, then fit the new
corner to the two moved tangent lines. No target is read at inference.
"""
import argparse
from functools import lru_cache
from pathlib import Path
import tempfile

import freetype as ft
import numpy as np
from scipy.spatial import cKDTree

from motion_cases import load_face
from motion_data import SOURCE,FOLDER,WEIGHTS,curves,describe,features
from motion_study import canonical
from motion_teacher import checked,masters,pack,SEED,SPAN
from outline import set_origin,trace,compile_otf
from prepare import digest,render
from study import PRECISE
from weight import master_files

STEPS=4.
RIDGE=.065
OFFSET=3.


def unit(p):
    return p/np.maximum(1.e-10,np.linalg.norm(p,axis=-1,keepdims=True))


def controls(loops):
    # Four control points per segment, with straight lines at constant speed.
    data=[]
    for tags,pts in loops:
        a=np.flatnonzero(tags==1)
        segments=(a[:,None]+np.arange(4))%len(tags)
        line=tags[segments[:,1]]==1
        block=pts[segments].copy()
        if line.any():
            p,q=block[line,:2].transpose(1,0,2)
            block[line]=p[:,None]+np.arange(4)[None,:,None]*(q-p)[:,None]/3.
        data.append(block)
    return np.concatenate(data)


def atlas(source,targets,step=STEPS):
    """Sample at shared parameter values and track the derivative at all weights."""
    original=controls(source)
    blocks=np.stack([original]+[controls(q) for q in targets],axis=1)
    length=np.linalg.norm(np.diff(original,axis=1),axis=2).sum(1)
    count=np.maximum(1,np.ceil(length/step).astype(int))
    idx=np.repeat(np.arange(len(original)),count)
    t=(np.arange(len(idx))-(np.cumsum(count)-count)[idx]+.5)/count[idx]
    u=1.-t
    basis=np.stack((u**3,3*u*u*t,3*u*t*t,t**3),axis=1)
    deriv=np.stack((-u*u,u*u-2*u*t,2*t*u-t*t,t*t),axis=1)
    data=blocks[idx]
    p=np.einsum("ij,ikjd->ikd",basis,data)
    d=unit(np.einsum("ij,ikjd->ikd",deriv,data))
    return p,d


def find(anchors,directions,points,tangents):
    """Match an incoming (-1) and an outgoing (+1) tangent independently."""
    probes=anchors[:,None]+directions*OFFSET
    sense=directions*np.array([-1.,1.])[None,:,None]
    dist,ix=cKDTree(points).query(probes,k=min(12,len(points)))
    if len(points)<2:
        raise ValueError("too few samples")
    angle=np.sum(sense[:,:,None]*tangents[ix],axis=3)
    cost=dist**2+32.*(1.-np.clip(angle,-1.,1.))
    best=cost.argmin(2)
    jj=np.take_along_axis(ix,best[:,:,None],axis=2).squeeze(-1)
    return jj,cost.min(2)


def transfer(anchors,directions,field):
    p,t=field
    jj,err=find(anchors,directions,p[:,0],t[:,0])
    shift=p[jj,1:]-p[jj,:1]
    # Each displacement is observed most accurately along the normal.
    normal=t[jj,1:,:][:,:,:,::-1]*[-1.,1.]
    conf=1./(1.+err/22.)
    weight=conf[:,:,None,None,None]*(normal[:,:,:,:,None]*normal[:,:,:,None,:]+RIDGE*np.eye(2))
    coeff=weight.sum(axis=1)
    rhs=(weight@shift[...,None]).sum(axis=1)
    move=np.linalg.solve(coeff,rhs)[...,0]
    return move,err


def projected(loops,fs,cp):
    gid=fs[400].get_char_index(cp)
    frames=[curves(fs[w],gid) for w in (400,*WEIGHTS)]
    src=frames[0]
    if any(len(dst)!=len(src) or any(not np.array_equal(s[0],d[0])
           for s,d in zip(src,dst,strict=True)) for dst in frames[1:]):
        return None
    pts,guide,_=describe(loops)
    a,g=pts[::4],guide[::4]
    directions=unit((g[:,2:6].astype(float)/127.5-1.).reshape(-1,2,2))
    delta,cost=transfer(a,directions,atlas(src,frames[1:]))
    return a,g,delta,cost


@lru_cache(None)
def regular(file):
    return ft.Face(str(file))


def scan(source,codes,file):
    face=regular(source)
    paths=[]
    for cp in codes:
        set_origin(face,SOURCE)
        tile=render(face,face.get_char_index(cp),SOURCE,[])
        paths.append(trace(tile,1,PRECISE["trace_args"]))
    compile_otf(dict(paths=paths,side=SOURCE),(),font_args=PRECISE["font_args"],font_output=file)
    return load_face(file,range(len(codes)))


def group(task):
    vf,source,codes=task
    fs=masters(vf)
    with tempfile.TemporaryDirectory() as folder:
        f,gids=scan(source,codes,Path(folder)/"part.otf")
        parts=[]
        counts=[]
        for cp,i in zip(codes,gids,strict=True):
            loops=canonical(curves(f,i))
            data=projected(loops,fs,cp)
            if data is None:
                counts.append(0)
                continue
            p,g,delta,cost=data
            good=(np.min(cost,axis=1)<31)&(np.max(cost,axis=1)<89)
            valid=(np.max(abs(delta),axis=-1)<=120.)
            take=good&valid.any(1)
            set_origin(f,SOURCE)
            image=render(f,i,SOURCE,[])
            m=np.where(valid[:,:,None],128+np.rint(delta),0).astype(np.uint8)
            a=features(image,p[take],g[take])
            b=m[take].reshape(len(a),6)
            counts.append(len(a))
            parts.append((a,b))
        return counts,np.vstack([a for a,b in parts]),np.vstack([b for a,b in parts])


def run(root,limit,workers):
    rows,source,vf=checked(root,limit)
    regular_file=master_files(root/"noto")[400]
    tasks=[(vf,regular_file,[q["codepoint"] for q in rows[i:i+SPAN]]) for i in range(0,len(rows),SPAN)]
    config=dict(via="projected",spacing=STEPS,ridge=RIDGE,offset=OFFSET,trace=PRECISE,
                regular=digest(regular_file))
    pack(root/FOLDER/f"projected-{len(rows)}",source,len(rows),tasks,group,config,workers)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--limit",type=int,default=16384)
    p.add_argument("--workers",type=int,default=2)
    a=p.parse_args()
    run(a.root,a.limit,a.workers)
