"""Estimate structural risk on 12 other pixel grids from one 512px tile.

Surrogate images are obtained solely by rasterizing the predicted outlines.
The target is absent even from the uncertain-pixel selection algorithm.
"""
import numpy as np
from adaptive import tiny
from critical import sensitive,windows
from grid_features import candidates
from large_input import exact,detail,QUERY
from panels_data import LEVELS
from preflight import pack
from rescan import quadratics
from single_precision import render

BAND=22
BLOCK=36


def sites(raw,s,cff,quad):
    area=exact(raw,s)
    hi=np.maximum(np.maximum(cff,quad),area)
    lo=np.minimum(np.minimum(cff,quad),area)
    initial=np.nonzero((hi>=128-BAND)&(lo<128+BAND))
    danger=np.zeros(len(initial[0]),bool)
    for grid in (cff,quad,area):
        danger|=sensitive(windows(grid,initial))
    local=np.stack([tiny(q) for q in cff])
    near=(np.abs(cff[initial].astype(float)-127.5)<=4)|(lo[initial]<128)&(hi[initial]>=128)
    use=danger|local[initial]|near
    idx=tuple(x[use] for x in initial)
    fine=detail(raw,idx,s)
    approx=candidates(area[idx],fine)
    where=np.column_stack(idx[1:]).astype(float)
    phase=(where+.5)*(512/s)
    bits=windows(cff,idx)
    sign=np.where(cff[idx]>=128,1.,-1.)
    q=np.column_stack((cff[idx],quad[idx],area[idx],approx))-127.5
    values=np.column_stack([np.full(len(sign),s),sign,sensitive(bits),danger[use],local[idx],
        q,q*sign[:,None],phase-np.rint(phase),where/s,
        fine,approx-area[idx][:,None],
        *(windows(grid,idx).astype(float)-127.5 for grid in (cff,quad,area))])
    if not np.isfinite(values).all():
        raise ValueError("nonfinite resampling data")
    return np.asarray(idx).T,values.astype(np.float32)


def view(paths,raw):
    if len(paths)!=len(raw) or not 0<len(raw)<=BLOCK:
        raise ValueError("mismatched native glyph batch")
    batch=pack(paths)
    cff,_,over=render(batch,"mj",LEVELS)
    quad=quadratics(batch,LEVELS)
    fields=[]
    ids=[]
    for j,s in enumerate(LEVELS):
        idx,x=sites(raw,s,cff[s],quad[s])
        row=np.column_stack([idx[:,0]*len(LEVELS)+j,idx[:,1:]])
        fields.append(x)
        ids.append(row)
    return np.concatenate(ids),np.concatenate(fields),cff,over


def batches(paths,raw):
    if len(paths)!=len(raw) or not len(raw):
        raise ValueError("wrong sample count")
    for j in range(0,len(raw),BLOCK):
        ids,values,images,overflow=view(paths[j:j+BLOCK],raw[j:j+BLOCK])
        ids[:,0]+=j*len(LEVELS)
        yield j,ids,values,images,overflow


def previous(scores):
    answer=np.zeros((len(scores),len(LEVELS)))
    if scores.shape!=(len(scores),len(QUERY)) or not np.isfinite(scores).all():
        raise ValueError("invalid request scores")
    answer[:,[LEVELS.index(s) for s in QUERY]]=scores
    return answer
