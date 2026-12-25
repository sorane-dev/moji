"""Keep the recovered Regular master fixed and inspect candidate weight changes.

The index map assigns each off-curve handle to its corresponding endpoint.
Relative handle vectors therefore survive interpolation in the font.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
import numpy as np
from scipy.sparse.linalg import spsolve

from motion_regularize import links,edges,CONFIG
from motion_source import samples
from outline_health import check,Trace,valid

UPEM=16384
SCALE=UPEM/1000.
ASCENT=round(.88*UPEM)
WEIGHTS=(300,500,700)


@dataclass
class ContourSet:
    tags:np.ndarray
    base:np.ndarray
    handles:np.ndarray
    ends:list
    segments:np.ndarray
    loop_sizes:list

    @classmethod
    def read(cls,loops):
        tags=[]
        points=[]
        ends=[]
        handles=[]
        segments=[]
        counts=[]
        n=0
        pos=0
        for t,p in loops:
            on=np.flatnonzero(t==1)
            if len(on)==0 or on[0]!=0:
                raise ValueError("missing contour start")
            after=np.roll(on,-1)
            width=np.diff(np.r_[on,len(t)])
            if not np.isin(width,(1,3)).all():
                raise ValueError("unsupported cubic")
            counts.append(len(t))
            cid=np.cumsum(t==1)-1
            owner=(cid+(np.arange(len(t))-on[cid]==2))%len(on)
            handles.append(owner+n)
            ids=np.column_stack((on,on,after,after))
            ids[width==3,1:3]=on[width==3,None]+[1,2]
            segments.append(ids+pos)
            tags.append(t)
            points.append(p)
            n+=len(on)
            pos+=len(t)
            ends.append(n)
        xy=np.vstack(points)
        base=np.rint((xy-[0,880])*[SCALE,-SCALE]).astype(np.int64)
        return cls(np.concatenate(tags),base,np.concatenate(handles),ends,np.vstack(segments),counts)

    def extend(self,shift):
        if shift.shape!=(self.ends[-1],2):
            raise ValueError("wrong on-curve count")
        return shift[self.handles]

    def trace(self,xy):
        t=Trace()
        pts=list(map(tuple,xy.tolist()))
        t.segments=[(pts[a],pts[b],pts[c],pts[d]) for a,b,c,d in self.segments.tolist()]
        t.ends=self.ends
        return t

    def health(self,xy,steps=24,cubic=True):
        t=self.trace(xy)
        return check(t,steps,cubic=cubic,focus=True)

    def skew(self,xy):
        a,b=self.segments[:,0],self.segments[:,-1]
        u,v=self.base[b]-self.base[a],xy[b]-xy[a]
        keep=(np.linalg.norm(u,axis=1)>32*SCALE)&(np.min(abs(u),axis=1)<.45*SCALE)
        cross=u[:,0]*v[:,1]-u[:,1]*v[:,0]
        return np.rad2deg(np.arctan2(np.abs(cross),np.sum(u*v,axis=1)))[keep]


def proposals(loops,delta,name):
    if name=="none":
        return delta
    p,adj=edges(loops)
    if delta.shape!=(len(p),3,2):
        raise ValueError("unexpected number of shifts")
    return np.stack([spsolve(links(p,adj,c,CONFIG[name]),delta[:,:,c]) for c in (0,1)],axis=2)


def quantize(shift,strength=1.):
    return np.rint(shift*[SCALE,-SCALE]*strength).astype(np.int64)


def study(root,section,epoch,profiles,limit):
    rows=list(islice(samples(root,section,epoch),limit))
    for profile in profiles:
        tallies={k:Counter() for k in WEIGHTS}
        angles={k:[] for k in WEIGHTS}
        for key,loops,delta in rows:
            item=ContourSet.read(loops)
            if profile==profiles[0]:
                guard=item.health(item.base)
                if not valid(guard):
                    raise ValueError((key,guard))
            moved=quantize(proposals(loops,delta,profile))
            for j,w in enumerate(WEIGHTS):
                target=item.base+item.extend(moved[:,j])
                health=item.health(target)
                tallies[w].update(k for k in ("self","curves","pairs","winding","degenerate") if health.get(k))
                tallies[w]["pass"]+=valid(health)
                angles[w].extend(item.skew(target).tolist())
        for k,stats in tallies.items():
            print(profile,k,len(rows),dict(stats),"skew",np.round(np.percentile(angles[k],[50,95,99]),4),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("profiles",nargs="+",choices=list(CONFIG))
    p.add_argument("--limit",type=int,default=128)
    a=p.parse_args()
    study(a.root,a.section,a.epoch,a.profiles,a.limit)
