"""Localized smooth perturbations from a measured canvas intensity error."""
from hashlib import sha256

import numpy as np
from canvas_sections import cut,encode,frame,windows
from local_curves import UNIT
from preflight import COORD

SEED=813910
EXTENT=(.35,.52,.75,1.05)
SCALES=(.42,.77,1.17,1.73)
WIDTH=32
MAX_SHIFT=1.25


def pulse(points,pos,extent,normal,amount,closed,*,smooth=True):
    # Avoid disturbing the endpoint or forcing a tangent at a corner.
    pos=float(np.clip(pos,.025,.975))
    extent=max(.012,min(.65,extent))
    times=[t for t in (pos-extent,pos,pos+extent) if .0001<t<.9999]
    offset=np.rint(normal*amount*UNIT*COORD)/COORD
    shifts=[offset if t==pos else np.zeros(2) for t in times]
    if len(points)==4 or not smooth:
        return cut(points,times,shifts,closed)
    # The normal displacement follows smoothstep on a straight segment.
    # Zero tangential error at the joins, exactly straight outside the pulse.
    result=[]
    a,b=np.asarray(points)
    start=0.
    prior=np.zeros(2)
    for end,delta in zip([*times,1.],[*shifts,np.zeros(2)],strict=True):
        x=a+(b-a)*start+prior
        z=a+(b-a)*end+delta
        chord=(b-a)*(end-start)/3
        if not (prior==delta).all():
            result.append(("curveTo",(tuple(x+chord),tuple(z-chord),tuple(z))))
        elif not closed or end<1.:
            result.append(("lineTo",(tuple(z),)))
        prior=delta
        start=end
    if closed:
        result.append(("closePath",()))
    return result


def proposals(path,sites,turn,width=WIDTH):
    if not sites or width<=0:
        raise ValueError("supply at least one conflict")
    rng=np.random.default_rng(SEED+turn+int.from_bytes(sha256(path.encode()).digest()[:5],"little"))
    commands,indices,segments,centers,normals=frame(path)
    info=[(s,windows(centers,normals,s)) for s in sites]
    info=[(s,w) for s,w in info if w]
    if not info:
        return []
    seen={path}
    result=[]
    for j in range(width*3):
        edits={}
        primary=(j+turn)%len(info)
        active=[primary] if j%5<4 else rng.permutation(len(info))[:4]
        for t in active:
            site,poss=info[t]
            s,_,_,_,gap=site
            radius=256./s
            head=0 if j%3==0 else int(rng.integers(min(len(poss),5)))
            chosen=poss[head:head+1]
            if j%4==3:
                chosen=poss[:rng.integers(2,5)]
            span=float(rng.choice(EXTENT))
            scale=float(rng.choice(SCALES))
            support=sum(min(w,span*radius) for _,_,_,_,w in chosen)
            # Invert the area of one canvas pixel to estimate how far the
            # nearest boundary needs to move. Always remeasure in Chrome.
            delta=(gap+1.5)/255.*radius**2/max(.3,support)
            magnitude=min(MAX_SHIFT,max(.035,delta*scale))
            if j%6==2:
                magnitude=rng.uniform(.04,.6)
            for k,center,half,n,_ in chosen:
                key=indices[k]
                if key in edits:
                    continue
                position=center+half*rng.uniform(-.8,.8)
                edits[key]=pulse(segments[k],position,2*half*span,n,magnitude,
                                 commands[key][0]=="closePath",smooth=j%5!=1)
        p=encode(commands,edits)
        if p not in seen:
            seen.add(p)
            result.append(p)
        if len(result)==width:
            break
    return result
