"""Try a small-size optical master with a separate outline fidelity budget.

The high-resolution print master remains untouched. Opposite winding, added
counter-contours and bitmap strikes are not among the available proposals.
Only measured errors in the supplied rasters trigger a change.
"""
import numpy as np
from dense_fit import emit
from dense_study import DENSE
from joint_fit import solver
from polish import error,update
from precision import SIZE,pieces
from preflight import pack
from quality import metrics
from scale_collect import PANELS,necessary_pixels

TEXT=tuple(sorted(s for s in PANELS if s<=64))


def compare(path,observations):
    keys=tuple(sorted(observations))
    tiles,_,leak=emit(pack([path]),keys,DENSE,False)
    stats={s:dict(metrics(observations[s][0],tiles[s][0]),overflow=bool(leak[s])) for s in keys}
    return tiles,stats


def conditions(obs,images,scores,scales):
    out={}
    for s in scales:
        if scores[s]["changed"]:
            guide=obs[s][0]
            out[s]={(int(y),int(x)):1 if guide[y,x]>=128 else -1 for y,x in necessary_pixels(guide,images[s][0])}
    return out


def improve(path,obs,*,scales=PANELS,span=5.,coefficient=.06,force=80.,rounds=24,limit=.74,smooth=.2):
    if not set(scales)<=set(obs) or 512 not in obs:
        raise ValueError("missing text samples")
    path0=path
    pins={}
    attempts=[]
    for j in range(rounds+1):
        images,status=compare(path,obs)
        active=conditions(obs,images,status,scales)
        item={"turn":j,"stats":status,"misses":len(active),
            "violations":sum(len(q) for q in active.values()),
            "gaps":float(sum(abs(float(images[s][0,y,x])-127.5) for s in active for y,x in active[s])),
            "lost":sum(status[s]["lost"] for s in scales),"native":status[512]["iou"]}
        if not any(v["overflow"] for v in status.values()):
            attempts.append((item,path))
        if not active or j==rounds:
            break
        for s,v in active.items():
            pins.setdefault(s,{}).update(v)
        if j==0 and span:
            sites=[(s,y,x) for s in active for y,x in active[s]]
            path=pieces(path0,SIZE,span,sites)
            images,_=compare(path,obs)
        fields={}
        for size,entries in pins.items():
            a=np.full((1,size,size),np.nan,dtype=np.float32)
            for (y,x),direction in entries.items():
                gap=direction*(127.5-float(images[size][0,y,x]))
                goal=min(4.,1.+.25*j)
                a[0,y,x]=direction*max(0.,gap+goal)/255.
            fields[size]=(force*(256./size)**2,a)
        if 512 not in fields:
            fields[512]=(coefficient,error(obs[512],images[512]))
        path=update(pack([path]),DENSE,fields,step=.86,damping=.012,smoothing=smooth,limit=limit,
                  iterations=40,binary=solver())["paths"][0]
    if not attempts:
        raise ValueError("all trials clipped")
    return min(attempts,key=lambda t:(t[0]["lost"],t[0]["misses"],t[0]["violations"],t[0]["gaps"],-t[0]["native"]))


def project(path,obs,*,rate=.5,force=60.,step=.078,margin=2.,penalty=.08,
            rounds=40,protection=None):
    """Trace the feasible high-resolution solutions with a growing active set."""
    if set(obs)!=set(PANELS):
        raise ValueError("incomplete multiscale observation")
    pinned={} if protection is None else {s:dict(p) for s,p in protection.items()}
    for turn in range(rounds+1):
        images,stats=compare(path,obs)
        constraints=conditions(obs,images,stats,PANELS)
        if not any(r["overflow"] for r in stats.values()):
            yield {"turn":turn,"stats":stats,"misses":len(constraints),
                  "lost":sum(x["lost"] for x in stats.values()),"native":stats[512]["iou"],
                  "held":sum(len(p) for p in pinned.values())},path
        if turn==rounds:
            break
        for s,v in constraints.items():
            pinned.setdefault(s,{}).update(v)
        fields={}
        for s,sites in sorted(pinned.items()):
            anchor=np.full((1,s,s),np.nan,dtype=np.float32)
            for (y,x),sign in sites.items():
                gap=(127.5-float(images[s][0,y,x]))*sign
                if gap>-margin*2:
                    anchor[0,y,x]=sign*max(0.,gap+margin)/255.
            if s!=512:
                fields[s]=(force*(256/s)**2,anchor)
        desired=rate*error(obs[512],images[512])
        if 512 in pinned:
            for (y,x),sign in pinned[512].items():
                gap=(127.5-float(images[512][0,y,x]))*sign
                if gap>-margin*2:
                    desired[0,y,x]=sign*4*max(0.,gap+margin)/255.
        fields[512]=(1.,desired)
        path=update(pack([path]),DENSE,fields,step=.91,damping=.035,smoothing=penalty,limit=step,
                    iterations=32,binary=solver())["paths"][0]
