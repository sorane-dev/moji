"""Tighten coverage on the supplied high-resolution grids after structural fit."""
from time import monotonic

import numpy as np
from balance_fit import evolve,subdivide
from canvas_fit import grade
from joint_fit import take,extend
from panels_fit import SIZES,BATCH,constraints
from preflight import pack
from polish import likeness
from single_precision import render

OPTIONS={
    "finest":({512:1.,256:.13},None,0),
    "mixed":({512:1.,256:.6,192:.3,128:.16,96:.08,64:.04},None,0),
    "local":({512:1.,256:.32,192:.13,128:.10},5.,30),
    "sharp":({512:1.,256:.22},2.,15),
}
STEPS=8
WEIGHTS={512:1.,256:.23,192:.085,128:.045}


def quality(obs,ink):
    native=likeness(obs[512],ink[512])
    score=sum(w*likeness(obs[s],ink[s]) for s,w in WEIGHTS.items())
    return native,score


def solve(paths,obs,mode,rounds):
    # grade indexes columns in input order, while constraints consumes SIZES.
    # The PNG loader supplies the five base sizes before the extra ones.
    obs={s:obs[s] for s in SIZES}
    weights,span,threshold=OPTIONS[mode]
    n=len(paths)
    state=pack(paths)
    ink,_,clip=render(state,"mj",SIZES)
    base,_=grade(obs,ink,clip)
    start,best=quality(obs,ink)
    selected=paths.copy()
    chosen=np.zeros(n,int)
    archive=constraints(obs,ink,base)
    if span is not None:
        state=subdivide(state,obs,ink,span,threshold)
        ink=render(state,"mj",SIZES)[0]
    for i in range(rounds):
        state=evolve(state,obs,ink,weights,archive,i)
        ink,_,clip=render(state,"mj",SIZES)
        flags,_=grade(obs,ink,clip)
        native,score=quality(obs,ink)
        # Each previously correct grid remains correct. Require the same on
        # each failing grid too before allowing any contour replacement.
        ok=(flags==0).all(1)&(native>=start-1e-8)&(score>best+1e-8)
        for j in np.flatnonzero(ok):
            selected[j]=state["paths"][j]
            chosen[j]=i+1
            best[j]=score[j]
        extend(archive,constraints(obs,ink,flags))
    return selected,chosen


def tighten(batch,obs,mode,*,rounds=STEPS):
    paths=batch["paths"]
    n=len(paths)
    if (not n or set(obs)!=set(SIZES) or any(x.shape!=(n,s,s) or x.dtype!=np.uint8
        for s,x in obs.items()) or mode not in OPTIONS or not 1<=rounds<=32):
        raise ValueError("invalid master request")
    start=monotonic()
    result=[]
    codes=[]
    for i in range(0,n,BATCH):
        sl=slice(i,i+BATCH)
        o={s:v[sl] for s,v in obs.items()}
        chosen,steps=solve(paths[sl],o,mode,rounds)
        result.extend(chosen)
        codes.extend(steps.tolist())
        if not i%(10*BATCH) or len(result)==n:
            print(mode,len(result),np.count_nonzero(codes),round(monotonic()-start,2),flush=True)
    return pack(result),np.asarray(codes)
