"""Apply only the supplied views, keeping other reference-free grids intact."""
from time import monotonic

import numpy as np
from canvas_fit import grade
from joint_fit import edit,extend,subdivide,take
from panels_data import LEVELS
from polish import likeness
from preflight import pack
from scale_collect import LIMIT,necessary_pixels
from single_precision import render

SIZES=(*LEVELS,512)
STEPS=10
BATCH=16
PASSES=((None,0.),(4.,.10),(1.5,.05))


def schedule(ranks,count):
    if (ranks.ndim!=2 or ranks.shape[1]!=len(LEVELS) or not 0<=count<=ranks.size
        or not np.array_equal(np.sort(ranks.ravel()),np.arange(ranks.size))):
        raise ValueError("invalid image acquisition order")
    return {s:np.flatnonzero(ranks[:,j]<count) for j,s in enumerate(LEVELS)}


def targets(measured,initial):
    n=len(measured)
    expected={s:images.copy() for s,images in initial.items()}
    supplied=np.zeros((n,len(SIZES)),bool)
    if set(initial)!=set(SIZES) or not all(v.shape==(n,s,s) for s,v in initial.items()):
        raise ValueError("misaligned trial renderings")
    for i,m in enumerate(measured):
        if 512 not in m or not set(m)<=set(SIZES):
            raise ValueError("incomplete inputs")
        for s,image in m.items():
            if image.shape!=(s,s) or image.dtype!=np.uint8:
                raise ValueError("bad panel image")
            expected[s][i]=image
            supplied[i,SIZES.index(s)]=True
    return expected,supplied


def grade_batch(ref,actual,clip,visible):
    # Explicit order matters because each glyph has its own input mask.
    flags,_=grade({s:ref[s] for s in SIZES},actual,clip)
    purchased=(flags*visible).sum(1)
    other=(flags*~visible).sum(1)
    score=likeness(ref[512],actual[512])
    return flags,purchased,other,score


def constraints(ref,actual,failures):
    result=[{} for _ in range(len(failures))]
    for i,j in zip(*np.nonzero(failures),strict=True):
        s=SIZES[j]
        tile=ref[s][i]
        result[i][s]={(a,b):1 if tile[a,b]>=128 else -1
                       for a,b in necessary_pixels(tile,actual[s][i])}
    return result


def repair(paths,measured,*,protect=()):
    """Start with the original CFF. Every change needs a measured improvement."""
    n=len(paths)
    initial,_,outside=render(pack(paths),"mj",SIZES)
    ref,supplied=targets(measured,initial)
    flags,observed,other,quality=grade_batch(ref,initial,outside,supplied)
    protected=[SIZES.index(s) for s in protect]
    best=observed.copy()
    loss=other.copy()
    fit=quality.copy()
    final=paths.copy()
    codes=np.zeros(n,int)
    for attempt,(span,pull) in enumerate(PASSES):
        ids=np.flatnonzero((best>0)|(loss>0))
        if not len(ids):
            break
        batch=pack([paths[i] for i in ids])
        target=take(ref,ids)
        ink=take(initial,ids)
        pins=constraints(target,ink,flags[ids])
        if span:
            batch=subdivide(batch,pins,span)
            ink,_,_=render(batch,"mj",SIZES)
        for j in range(STEPS):
            if not len(ids):
                break
            batch=edit(batch,ink,target,pins,j,pull)
            ink,_,clip=render(batch,"mj",SIZES)
            errors,known,extra,scores=grade_batch(target,ink,clip,supplied[ids])
            for k,i in enumerate(ids):
                if (scores[k]>=quality[i]-LIMIT and known[k]<observed[i] and
                    (not protected or not errors[k,protected].any()) and
                    (known[k],extra[k],-scores[k])<(best[i],loss[i],-fit[i])):
                    final[i]=batch["paths"][k]
                    codes[i]=attempt*STEPS+j+1
                    best[i],loss[i],fit[i]=known[k],extra[k],scores[k]
            remain=np.flatnonzero((best[ids]>0)|(loss[ids]>0))
            if len(remain):
                pins=[pins[i] for i in remain]
                target=take(target,remain)
                batch=pack([batch["paths"][i] for i in remain])
                ink=take(ink,remain)
                extend(pins,constraints(target,ink,errors[remain]))
            ids=ids[remain]
    return final,codes,best,loss


def fit(batch,measured,*,protect=()):
    start=monotonic()
    paths=batch["paths"]
    if len(paths)!=len(measured):
        raise ValueError("missing observations")
    final=[];decisions=[]
    for j in range(0,len(paths),BATCH):
        subset=slice(j,j+BATCH)
        result,codes,missing,changed=repair(paths[subset],measured[subset],protect=protect)
        final.extend(result)
        decisions.extend(np.column_stack([codes,missing,changed]).tolist())
        if not j%(BATCH*10) or len(final)==len(paths):
            data=np.asarray(decisions)
            print("recover",len(final),np.count_nonzero(data,axis=0).tolist(),round(monotonic()-start,2),flush=True)
    return pack(final),np.asarray(decisions)
