"""Explore local contour subdivision using actual discrepancies in Chrome.

Every candidate affects a single requested site or an independent subset.
A Bézier split preserves the path before font quantization. The optional
compact normal pulse moves only the portion of a line inside one cell.
"""
from hashlib import sha256
from itertools import pairwise
import numpy as np
from fontTools.misc.bezierTools import splitCubicAtT
from fontTools.pens.recordingPen import RecordingPen,replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from local_curves import UNIT
from preflight import COORD

SEED=884301
SAMPLES=36
SPANS=(.3,.5,.8)
MODES=("split","stretch","both")


def encode(commands,sub):
    pen=SVGPathPen(None)
    patches=[]
    for j,item in enumerate(commands):
        if j in sub:
            patches.extend(sub[j])
        else:
            patches.append(item)
    replayRecording(patches,pen)
    return pen.getCommands()


def frame(path):
    r=RecordingPen()
    parse_path(path,r)
    commands=r.value
    segments=[];indices=[]
    for j,(op,c) in enumerate(commands):
        if op=="moveTo":
            first=last=c[0]
        elif op=="qCurveTo" and len(c)==2:
            # Path simplification may recover an exact quadratic segment.
            # Elevate its degree for subdivision without approximating it.
            control,end=map(np.asarray,c)
            start=np.asarray(last)
            segments.append((last,tuple((start+2*control)/3),tuple((end+2*control)/3),c[-1]))
            indices.append(j)
            last=c[-1]
        elif op in ("lineTo","curveTo","closePath"):
            end=c[-1] if c else first
            if op=="curveTo" or end!=last:
                segments.append((last,*c) if op=="curveTo" else (last,end))
                indices.append(j)
            last=end
        else:
            raise ValueError("unsupported operator")
    if not segments:
        raise ValueError("no contour")
    nodes=np.array([[q[0],q[0],q[1],q[1]] if len(q)==2 else q for q in segments])/UNIT
    t=np.linspace(0.,1.,SAMPLES+1)
    b=1.-t
    blend=np.stack([b**3,3*b*b*t,3*b*t*t,t**3],1)
    chords=np.stack([b,t],1)
    curves=blend@nodes
    mask=np.array([len(q)==2 for q in segments])
    curves[mask]=chords@nodes[mask][:,[0,3]]
    left,right=curves[:,:-1],curves[:,1:]
    sign=np.sign(np.sum(left[:,:,0]*right[:,:,1]-left[:,:,1]*right[:,:,0]))
    if sign==0:
        raise ValueError("no winding")
    delta=right-left
    normal=sign*np.stack((delta[:,:,1],-delta[:,:,0]),2)
    return commands,indices,segments,(left+right)/2,normal


def windows(centers,normal,site):
    s,y,x,direction,_=site
    size=256./s
    origin=np.array([x+.5,round(.88*s)-y-.5])*size+[0.,(.12*256)]
    distance=np.max(np.abs((centers-origin)/size),2)
    active=np.clip((.63-distance)/.2,0.,1.)
    length=np.linalg.norm(normal,axis=2)
    mass=active*length
    weight=mass.sum(1)
    order=np.argsort(-weight,kind="stable")
    result=[]
    for k in order[:9]:
        if weight[k]<.025:
            break
        a=mass[k]
        times=(np.arange(SAMPLES)+.5)/SAMPLES
        pos=float(np.average(times,weights=a))
        n=np.sum(active[k,:,None]*normal[k],axis=0)
        if np.linalg.norm(n)<1e-7:
            continue
        n=n/np.linalg.norm(n)*direction
        extent=min(.44,size/length[k].sum()*.5)
        result.append((int(k),pos,extent,n,float(weight[k])))
    return result


def cut(points,times,dx,last):
    if not times or not all(0.<t<1. for t in times) or any(u>=v for u,v in pairwise(times)):
        raise ValueError("unordered curve breaks")
    shifts=[np.zeros(2),*dx,np.zeros(2)]
    if len(shifts)!=len(times)+2:
        raise ValueError("incomplete offsets")
    segments=[]
    if len(points)==2:
        a,b=np.array(points)
        for t,m in zip([*times,1.],shifts[1:],strict=True):
            segments.append(("lineTo",(tuple(a*(1.-t)+b*t+m),)))
    else:
        for j,curve in enumerate(splitCubicAtT(*points,*times)):
            _,x,y,z=map(np.array,curve)
            # Both controls adjoining a break move with the common endpoint.
            segments.append(("curveTo",(tuple(x+shifts[j]),tuple(y+shifts[j+1]),tuple(z+shifts[j+1]))))
    if last:
        if len(points)!=2:
            raise ValueError("implicit close must be linear")
        segments[-1]=("closePath",())
    return segments


def command(points,pos,extent,n,width,amount,spacing,closed):
    extent=max(.0025,extent*width)
    pos=float(np.clip(pos,.001,.999))
    gaps=sorted(t for t in (pos-extent,pos,pos+extent) if 1.e-6<t<1.-1.e-6)
    delta=np.rint(n*amount*UNIT*COORD)/COORD
    if spacing==1:
        times=[pos]
        offsets=[delta]
    else:
        times=gaps
        offsets=[delta if t==pos else np.zeros(2) for t in gaps]
    return cut(points,times,offsets,closed)

def proposals(path,sites,turn,width=28,mode="both"):
    if mode not in MODES or width<1:
        raise ValueError("invalid search")
    rng=np.random.default_rng(SEED+turn+int.from_bytes(sha256(path.encode()).digest()[:5],"little"))
    commands,indices,segments,centers,normals=frame(path)
    cases=[(s,windows(centers,normals,s)) for s in sites]
    cases=[v for v in cases if v[1]]
    if not cases:
        return []
    output=[];seen={path}
    for rep in range(width*3):
        if len(output)>=width:
            break
        if rep%3!=2:
            groups=[cases[(turn+rep-rep//3)%len(cases)]]
        else:
            groups=[cases[i] for i in rng.permutation(len(cases))[:5]]
        keep=mode=="split" or mode=="both" and rep%5==1
        plan={}
        for site,choices in groups:
            selected=choices
            if rep%4==0:
                selected=choices[:1]
            elif rep%4==2:
                selected=[choices[rng.integers(min(len(choices),5))]]
            elif rep%4==3:
                selected=[x for x in choices if rng.random()<.55]
            for k,pos,extent,n,_w in selected:
                index=indices[k]
                if index in plan:continue
                center=pos+extent*rng.uniform(-.64,.64)
                size=float(rng.uniform(.45,1.4))
                amount=0. if keep else min(1.0,float(rng.choice(SPANS))*(.48+.64*rng.random()))
                if rep%6==0:amount*=.32
                spacing=1 if keep and rng.random()<.65 else 3
                plan[index]=command(segments[k],center,extent,n,size,amount,spacing,commands[index][0]=="closePath")
        if not plan:
            continue
        result=encode(commands,plan)
        if result not in seen:
            seen.add(result)
            output.append(result)
    return output
