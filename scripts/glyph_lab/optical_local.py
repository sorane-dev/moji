"""Improve the native optical master without sacrificing measured text sizes."""
from hashlib import sha256

import numpy as np

from canvas_knots import render
from dense_fit import emit
from dense_study import DENSE
from endpoint_fit import clear
from joint_fit import solver
from optical_text import compare
from outline_cleanup import measurements
from polish import error,update
from preflight import pack,strokes

SEED=952660


def propose(path,high,turn,n=28):
    start=pack([path])
    native=emit(start,(512,),DENSE,False)[0][512]
    fields={512:(1.,error(high,native))}
    trial=update(start,DENSE,fields,step=.9,damping=.06,smoothing=.08,
                 limit=(.38,.22,.12,.06)[turn%4],iterations=36,binary=solver())
    cmds,points,_=strokes(path)
    other,after,_=strokes(trial["paths"][0])
    if cmds!=other or after.shape!=points.shape:
        raise ValueError("unexpected change of cubic structure")
    delta=after-points
    rng=np.random.default_rng(SEED+turn+int.from_bytes(sha256(path.encode()).digest()[:5],"little"))
    power=np.linalg.norm(delta,axis=1)
    if power.sum()<1e-7:
        return []
    out=[]
    seen={path}
    for i in range(n):
        # Large radius first. Smaller, disconnected changes are possible
        # when several sensitive text features are close to one another.
        k=rng.choice(len(points),p=power/power.sum())
        radius=(2000.,600.,240.,90.,38.)[(i+turn)%5]
        dist=np.linalg.norm(points-points[k],axis=1)
        weight=np.exp(-.5*(dist/radius)**2)
        if i%3==0:
            weight=1-weight
        elif i%3==1:
            weight[dist>=radius]=0.
        if i%4==3:
            weight*=rng.random(len(points))>.5
        path2=render(cmds,points+delta*weight[:,None])
        if path2 not in seen:
            seen.add(path2)
            out.append(path2)
    return out


def localize(initial,obs,rounds=12,width=28,*,verbose=False):
    sizes=tuple(sorted(obs))
    if not sizes or sizes[-1]!=512:
        raise ValueError("missing high-resolution target")
    _,stats=compare(initial,obs)
    if any(row["changed"] or row["overflow"] for row in stats.values()) or not clear(initial):
        raise ValueError("local refinement requires a clean feasible point")
    quality=stats[512]["iou"]
    path=initial
    history=[]
    for j in range(rounds):
        variants=propose(path,obs[512],j,width)
        if not variants:
            break
        flags,score=measurements(variants,np.zeros(len(variants),int),obs,sizes)
        viable=(~flags.any(1))&(score[:,-1]>quality)
        chosen=None
        for k in np.argsort(-score[:,-1],kind="stable"):
            if viable[k] and clear(variants[k]):
                path=variants[k]
                quality=float(score[k,-1])
                chosen=int(k)
                break
        history.append([chosen,int(viable.sum()),quality])
        if verbose:
            print("local",j,*history[-1],flush=True)
    return path,history
