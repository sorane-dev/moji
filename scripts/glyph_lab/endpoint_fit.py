"""Second pass for very close contacts at the ends of adjacent Béziers."""

from itertools import islice

from dense_fit import emit
from dense_study import DENSE
from geometry_fit import minimal,test,unique
from outline_cleanup import PANELS,nudge,review,valid
from preflight import certify,pack

RESOLUTION=512


def clear(path,steps=1024):
    glyph=pack([path])
    return all(valid(review(glyph,steps,cubic=True,focus=focus)[0]) for focus in (False,True))


def refine(path,sizes=PANELS,*,steps=1024,focus=True):
    original=emit(pack([path]),sizes,DENSE,False)[0]
    proposals=nudge(path,width=5,steps=max(RESOLUTION,steps//2),focus=focus,lengths=(1,2,3,6,12))
    for variants in (proposals,minimal(path)):
        choices=iter(unique(variants))
        while block:=list(islice(choices,8)):
            for row in test(block,original,sizes):
                if (not any(row["misses"]) and clear(row["path"],steps)
                    and certify(row["path"])):
                    return row
    raise ValueError("could not separate adjacent arcs")


def smooth(batch,sizes=PANELS):
    paths=batch["paths"].copy()
    changes={}
    for i,status in enumerate(review(batch,RESOLUTION,cubic=True,focus=True)):
        if valid(status):
            continue
        row=refine(paths[i],sizes)
        paths[i]=row["path"]
        changes[i]={k:row[k] for k in ("kind","misses","iou")}
        print("endpoint",i,row["kind"],flush=True)
    return pack(paths),changes
