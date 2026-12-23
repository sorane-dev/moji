"""Infer integral TrueType quadratic handles between learned on-curve points.

Use the local chord frame to seed a signed normal-distance fit. Search a
neighbourhood of the nearest quarter-pixel control, then elevate the selected
quadratic exactly to cubic form before raster verification.
"""
import numpy as np
from fontTools.pens.svgPathPen import SVGPathPen
from local_curves import contours
from node_lines import Loop,attach,draw,lines

SHIFTS=np.array([(i,j) for i in (0,1,-1,2,-2) for j in (0,1,-1,2,-2)])
ALIGN=np.array([0.,-.25])


def components(t,a,b,p):
    u=2*t*(1-t)
    left=b-a
    offset=p-(a+b)/2
    xy=a+t[...,None]*left+u[...,None]*offset
    d=left+(2-4*t[...,None])*offset
    return xy,d,u


def nearest(t,x,a,b,q,steps):
    for _ in range(steps):
        y,d,_=components(t,a,b,q)
        move=((x-y)*d).sum(-1)/np.maximum(1.e-5,(d*d).sum(-1))
        t=np.clip(t+move,0.,1.)
    return t


def quadratic(x,a,b):
    chord=b-a
    length=np.linalg.norm(chord)
    if length<6 or len(x)<7:
        return None
    delta=np.diff(x,axis=0)
    arclen=np.r_[0,np.cumsum(np.linalg.norm(delta,axis=1))]
    if arclen[-1]>1.62*length or arclen[-1]<.65*length:
        return None
    e=chord/length
    n=np.array([-e[1],e[0]])
    z=(x-a)/length
    u,v=z@e,z@n
    if np.max(np.abs(v))*length<.65:
        return None
    good=(arclen>1)&(arclen<arclen[-1]-1.)
    if good.sum()<5:
        return None
    x=x[good]
    u=u[good]
    v=v[good]
    # For control (c,d), x=t+(2c-1)t(1-t), y=2dt(1-t).
    # Eliminate t to obtain a linear estimate in the measured coordinates.
    z=np.column_stack((u*(1-u),v*(2*u-1),-v*v))
    guess=np.linalg.lstsq(z,v,rcond=1.e-6)[0]
    c,d=(1.+guess[1])/2,guess[0]/2
    c=np.clip(c,-.15,1.15)
    d=np.clip(d,-.8,.8)
    control=a+length*(c*e+d*n)
    t=arclen[good]/arclen[-1]
    for k in range(5):
        t=nearest(t,x,a,b,control,3 if not k else 1)
        y,g,h=components(t,a,b,control)
        normals=g[:,::-1]*np.array([-1,1])/np.maximum(np.linalg.norm(g,axis=1,keepdims=True),.0001)
        residual=((x-y)*normals).sum(-1)
        j=h[:,None]*normals
        weights=1/np.sqrt(.2+residual**2)
        change=np.linalg.solve((j.T*weights)@j+np.eye(2)*.003,(j.T*weights)@residual)
        control=control+change
        if np.linalg.norm(change)<.02:
            break
    if (np.linalg.norm(control-a)+np.linalg.norm(control-b))>2.35*length or np.mean(residual**2)>.16:
        return None
    rough=np.rint(control-ALIGN)+ALIGN
    options=(rough+SHIFTS)[:,None,:]
    t=nearest(t[None,:],x,a,b,options,3)
    y,g,h=components(t,a,b,options)
    dist=np.linalg.norm(y-x,axis=2)
    loss=np.mean(dist**2,axis=1)
    take=int(loss.argmin())
    q=options[take,0]
    if min(np.linalg.norm(q-a),np.linalg.norm(b-q))<1:
        return None
    if np.max(np.abs((q-a)@n))<1.:
        return None
    return q,float(np.sqrt(loss[take])),float(dist[take].max())


def arches(loop,p,assignment):
    mapping={k:j for k,(j,d) in assignment.items()
        if d<=2.25 and p["score"][j]>=1.2 and p["confidence"][j]>=.44}
    keys=sorted(mapping)
    if len(keys)<2:
        return {}
    choices={}
    n=len(loop.vertices)
    for a,b in zip(keys,keys[1:]+[keys[0]],strict=True):
        i,j=mapping[a],mapping[b]
        start,end=p["xy"][[i,j]]
        indices=np.arange(a,b if b>a else b+n)%n
        if len(indices)>28:
            continue
        x=np.concatenate([loop.samples[h] for h in indices])
        proposal=quadratic(x,start,end)
        if proposal is None:
            continue
        q,err,peak=proposal
        if err>.16 or peak>.7:
            continue
        forward=(q-start)/np.linalg.norm(q-start)
        reverse=(q-end)/np.linalg.norm(q-end)
        first=p["heading"][i]@forward
        last=p["heading"][j]@reverse
        agreement=max(min(first[0],last[1]),min(first[1],last[0]))
        if agreement<.935:
            continue
        run=(b,start,end,(start+2*q)/3,(end+2*q)/3)
        choices[a]=(err,peak,run)
    return choices


def curves(path,points):
    loops=[Loop.read(cmd) for cmd in contours(path)]
    locations=attach(loops,points)
    data=[arches(loop,points,site) for loop,site in zip(loops,locations,strict=True)]
    seen=set()
    for rule in ("straight","precise","trim"):
        linear=[lines(loop,points,site,rule) for loop,site in zip(loops,locations,strict=True)]
        for tag,cap in (("line",0.),("small",.065),("all",.16)):
            total=0
            drawpath=SVGPathPen(None)
            for loop,chords,arcs in zip(loops,linear,data,strict=True):
                pieces=chords.copy()
                n=len(loop.vertices)
                busy={t%n for a,(b,*_) in chords.items() for t in range(a,b if b>a else b+n)}
                origins={b for b,*_ in chords.values()}
                for a,(cost,peak,spec) in arcs.items():
                    if cost>cap or peak>cap*4+.03:
                        continue
                    b=spec[0]
                    use={k%n for k in range(a,b if b>a else b+n)}
                    if use&busy or (use-{a})&origins:
                        continue
                    pieces[a]=spec
                total+=len(pieces)
                draw(loop,drawpath,pieces)
            entry=drawpath.getCommands()
            if total and entry not in seen:
                seen.add(entry)
                yield rule+"-"+tag,total,entry
