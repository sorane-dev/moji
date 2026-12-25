"""Find small repairs for compiled CFF without querying the original master.

The base comparison uses the input CFF's own FreeType renderings. An optional
canvas objective matches its own browser images as well. Neither uses GJ ids.
"""
from itertools import islice

import numpy as np
from io import BytesIO
from preflight import certify,trial
from dense_fit import emit
from dense_study import DENSE
from outline_cleanup import (
    UNIT, PANELS, raw_font, measurements, priority, repairs, review, snapped, values,
)
from outline_math import straighten
from outline_health import valid
from preflight import pack

RESOLUTION=512


def invalid(batch):
    return [i for i,item in enumerate(review(batch,RESOLUTION,cubic=True)) if not valid(item)]


def prevent(path):
    lattice=snapped(path)
    clipped=straighten(lattice,UNIT,line=False)
    if clipped!=lattice:
        yield "clamp",clipped
    direct=straighten(lattice,UNIT)
    if direct!=lattice and direct!=clipped:
        yield "line",direct


def minimal(path):
    yield from prevent(path)
    for key,p in values(path):
        yield key,p
        for name,t in prevent(p):
            yield key+"-"+name,t


def more(path):
    for key,p in repairs(path):
        yield key,p
        for name,t in prevent(p):
            yield key+"-"+name,t


def unique(variants):
    seen=set()
    for key,value in variants:
        if value and value not in seen:
            yield key,value
            seen.add(value)


def test(pairs,base,sizes):
    names,paths=zip(*pairs,strict=True)
    quick=review(pack(list(paths)),64,cubic=True)
    passing=[k for k,t in enumerate(quick) if valid(t)]
    if not passing:
        return []
    small=[paths[k] for k in passing]
    flags,quality=measurements(small,np.zeros(len(small),int),base,sizes)
    out=[]
    for j,k in enumerate(passing):
        row={"kind":names[k],"path":paths[k],"valid":True,
             "misses":flags[j].tolist(),"iou":quality[j].tolist()}
        out.append(row)
    return sorted(out,key=priority)


def options(path,sizes=PANELS):
    base,_,_=emit(pack([path]),sizes,DENSE,False)
    for generator in (minimal,more):
        attempts=iter(unique(generator(path)))
        while block:=list(islice(attempts,16)):
            for row in test(block,base,sizes):
                yield row


def local(path,sizes=PANELS):
    from outline_cleanup import nudge,separate
    from itertools import chain
    base,_,_=emit(pack([path]),sizes,DENSE,False)
    attempts=iter(unique(chain(nudge(path,width=4,steps=RESOLUTION,lengths=(1,2,4,8,16)),separate(path))))
    while block:=list(islice(attempts,16)):
        yield from test(block,base,sizes)


def choose(path,sizes=PANELS,*,require_display=False):
    def accepts(opt):
        if not require_display:
            return True
        p=opt['path']
        return not trial(pack([p]),(2048,2047,2000),early=True) and certify(p)

    best=None
    for opt in options(path,sizes):
        if best is not None and priority(best)<=priority(opt):
            continue
        result=review(pack([opt["path"]]),RESOLUTION,cubic=True)[0]
        if valid(result) and accepts(opt):
            best=opt
            if not any(best["misses"]):
                return best
    for opt in local(path,sizes):
        if best is not None and priority(best)<=priority(opt):
            continue
        if not invalid(pack([opt["path"]])) and accepts(opt):
            best=opt
            if not any(best["misses"]):
                return best
    return best


def finish(batch,indices,changes,*,steps=512,sizes=PANELS):
    """Install a complete set of edits only after post-compilation preflight."""
    from preflight import CHECK
    from press_study import sweep
    paths=list(batch["paths"])
    if sorted(set(indices))!=indices or any(i<0 or i>=len(paths) for i in indices):
        raise ValueError("invalid glyph order")
    if not indices and not changes:
        return pack(paths),{}
    edits={}
    for i,entry in zip(indices,changes,strict=True):
        if not entry or entry.get("index",i)!=i or not entry["valid"] or any(entry["misses"]):
            raise ValueError(f"unresolved outline at position {i}")
        paths[i]=entry["path"]
        edits[i]={k:entry[k] for k in ("kind","misses","iou")}
    trial=pack([paths[i] for i in indices])
    if not all(map(valid,review(trial,steps,cubic=True))):
        raise ValueError("invalid outline after cleanup")
    failed=sweep(BytesIO(raw_font(trial)),len(indices),sizes=CHECK)
    if failed:
        for local,issues in sorted(failed.items()):
            i=indices[local]
            other=choose(batch["paths"][i],sizes,require_display=True)
            if not other or any(other["misses"]):
                raise ValueError(f"no safe replacement at {i}")
            paths[i]=other["path"]
            edits[i]={key:other[key] for key in ("kind","misses","iou")}
            edits[i]["display"]={"sizes":issues,"prior":changes[local]["kind"]}
            print("reselected",i,edits[i]["kind"],flush=True)
    return pack(paths),edits


def tidy(batch,sizes=PANELS):
    flagged=invalid(batch)
    entries=[]
    for i in flagged:
        row=choose(batch["paths"][i],sizes)
        entries.append(dict(row,index=i) if row else None)
    return finish(batch,flagged,entries,sizes=sizes)
