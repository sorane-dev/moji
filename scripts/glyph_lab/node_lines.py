"""Use predicted vertex positions to collapse a run of almost straight cubics.

The input drawing provides contour order. A model that fails to identify a
point cannot remove a contour. Test every proposed replacement in the compiled
font against the admitted observations before using it.
"""
from dataclasses import dataclass

import numpy as np
from fontTools.pens.svgPathPen import SVGPathPen
from local_curves import contours
from nodes_data import REMAINDER,SIDE,UNIT
from nodes_predict import interval
from scipy.spatial import cKDTree

HEIGHT=(SIDE-REMAINDER)*UNIT
SCALE=10.
RECIPES={
   # Minimum log odds, phase confidence, distance to outline knot, chord tolerance.
   "straight":(3.5,.65,.9,.14),"precise":(2.,.56,1.6,.26),
   "broad":(.9,.30,2.,.45),"trim":(2.,.35,3.6,.55),
}
T=np.linspace(0,1,13)
CUBIC=np.column_stack(((1-T)**3,3*T*(1-T)**2,3*T*T*(1-T),T**3))


@dataclass
class Loop:
    vertices:np.ndarray
    arcs:list
    samples:list

    @classmethod
    def read(cls,commands):
        starts=np.array([p[-1] for _,p in commands[:-1]])/SCALE
        curves=[np.asarray(p)/SCALE for op,p in commands[1:]]
        pixels=[]
        for start,curve in zip(starts,curves,strict=True):
            if len(curve)==3:
                pixels.append(CUBIC@np.vstack((start,curve)))
            else:
                pixels.append(np.stack((start,curve[-1])))
        return cls(starts,curves,pixels)


def glyph_points(pred,k):
    chosen=interval(pred["id"],k)
    p={key:v[chosen] for key,v in pred.items() if key!="id"}
    yy,xx=p["points"].T
    p["xy"]=np.column_stack((xx,HEIGHT-yy))
    p["heading"]=p["direction"][:,:,::-1]*np.array([1.,-1.])
    return p


def attach(loops,points):
    groups=[{} for _ in loops]
    ends=np.cumsum([len(loop.vertices) for loop in loops])
    distance,idx=cKDTree(np.concatenate([v.vertices for v in loops])).query(points["xy"])
    ring=np.searchsorted(ends,idx,side="right")
    offset=idx-np.r_[0,ends][ring]
    rank=points["score"]+np.log(points["confidence"].clip(.01))-1.5*distance
    for j in np.argsort(-rank,kind="stable"):
        groups[ring[j]].setdefault(int(offset[j]),(int(j),float(distance[j])))
    return groups


def support(a,b,vec,p):
    # Test both possible contour directions. The reference can be quadratic
    # while a CFF trace of the same outline has reversed winding.
    forward=p["heading"][a]@vec
    backward=p["heading"][b]@(-vec)
    score=max(min(forward[0],backward[1]),min(forward[1],backward[0]))
    return score>.965


def lines(loop,points,assignment,rule):
    threshold,prob,reach,epsilon=RECIPES[rule]
    n=len(loop.vertices)
    mapping={k:j for k,(j,distance) in assignment.items() if distance<=reach
        and points["score"][j]>=threshold and points["confidence"][j]>=prob}
    keys=sorted(mapping)
    if len(keys)<2:
        return {}
    replacements={}
    for a,b in zip(keys,keys[1:]+[keys[0]],strict=True):
        u,v=mapping[a],mapping[b]
        start,end=points["xy"][[u,v]]
        chord=end-start
        distance=np.linalg.norm(chord)
        if distance<5. or not support(u,v,chord/distance,points):
            continue
        indices=np.arange(a,b if b>a else b+n)%n
        samples=np.concatenate([loop.samples[i] for i in indices])-start
        direction=chord/distance
        q=samples@direction
        lateral=np.abs(samples@np.array([direction[1],-direction[0]]))
        bound=epsilon+np.maximum(0.,1.-np.minimum(q,distance-q)/2)*(.4*reach)
        if (np.min(q)<-reach or np.max(q)>distance+reach or
            np.max(lateral-bound)>1.e-5 or np.min(np.diff(q))<-reach):
            continue
        replacements[a]=(b,start,end)
    return replacements


def point(q):
    return tuple((q*SCALE).tolist())


def draw(loop,pen,replacements,*,move=False):
    n=len(loop.vertices)
    nodes=loop.vertices.copy()
    for a,(b,start,end,*_) in replacements.items():
        nodes[a]=start
        nodes[b]=end
    start=min(replacements,default=0)
    pen.moveTo(point(nodes[start]))
    k=start
    for _ in range(n):
        if k in replacements:
            nxt,_,end,*controls=replacements[k]
            if controls:
                pen.curveTo(*(point(q) for q in controls),point(end))
            else:
                pen.lineTo(point(end))
        else:
            nxt=(k+1)%n
            curve=loop.arcs[k]
            if len(curve)==1:
                pen.lineTo(point(nodes[nxt]))
            else:
                a,b,_=curve
                if move:
                    a=a+nodes[k]-loop.vertices[k]
                    b=b+nodes[nxt]-loop.vertices[nxt]
                pen.curveTo(point(a),point(b),point(nodes[nxt]))
        if nxt==start:
            pen.closePath()
            return
        k=nxt
    raise ValueError("unexpected contour order")


def proposals(path,points):
    loops=[Loop.read(cmd) for cmd in contours(path)]
    locations=attach(loops,points)
    seen=set()
    for mode in RECIPES:
        changes=[lines(item,points,match,mode) for item,match in zip(loops,locations,strict=True)]
        count=sum(map(len,changes))
        if not count:
            continue
        for translate in (False,True):
            p=SVGPathPen(None)
            for loop,replacements in zip(loops,changes,strict=True):
                draw(loop,p,replacements,move=translate)
            example=p.getCommands()
            if example in seen:
                continue
            seen.add(example)
            yield mode+("-move" if translate else ""),count,example
