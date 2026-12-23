"""Constrain differences between nearby learned displacements only as needed.

For each point on an outline, project onto nearby edges of the *input*
outline. Relative displacements are linear in the endpoint variables, even
on cubics with attached handles. Refine all three masters simultaneously.
None of these constraints replace the subsequent rendering/geometry audit.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import spsolve

from comparison import read
from motion_geometry import ContourSet,quantize
from motion_regularize import CONFIG,edges,links
from motion_select import native,measure
from motion_source import samples


@dataclass
class Neighbors:
    matrix:csr_matrix
    distance:np.ndarray
    direction:np.ndarray

    def risk(self,v,limit):
        shifts=(self.matrix@v.reshape(len(v),-1)).reshape(-1,3,2)
        approach=-np.einsum("ijk,ik->ij",shifts,self.direction)
        # In addition to contacts, penalise large shears near small vertices.
        stretch=.48*np.linalg.norm(shifts,axis=-1)
        return np.maximum(approach,stretch).max(1)/(self.distance*limit)


def polygon(item,interval):
    """Polyline and linear interpolation weights of each sampled point."""
    corners=item.base[item.segments].astype(float)*[1.,-1.]*(1000./16384)
    linear=item.segments[:,0]==item.segments[:,1]
    length=np.linalg.norm(np.diff(corners,axis=1),axis=2).sum(1)
    count=np.maximum(np.ceil(length/interval).astype(int),np.where(linear,1,5))
    k=np.repeat(np.arange(len(count)),count)
    offsets=np.cumsum(count)
    t=(np.arange(len(k))-np.repeat(offsets-count,count))/count[k]
    s=1.-t
    basis=np.stack((s**3,3*s*s*t,3*s*t*t,t**3),1)
    basis[linear[k]]=np.stack((s[linear[k]],np.zeros(linear[k].sum()),np.zeros(linear[k].sum()),t[linear[k]]),axis=1)
    coords=np.einsum("ij,ijk->ik",basis,corners[k])
    columns=item.handles[item.segments[k,::3]]
    values=np.column_stack((basis[:,:2].sum(1),basis[:,2:].sum(1)))
    table=csr_matrix((values.ravel(),(np.arange(len(k)).repeat(2),columns.ravel())),
                      shape=(len(k),len(count)))
    ends=offsets[np.array(item.ends)-1]
    next_id=np.arange(len(k))+1
    next_id[ends-1]=np.r_[0,ends[:-1]]
    return coords,table,k,next_id


def neighbors(item,interval=8.,radius=30.):
    """Find nearest source points on distinct edges before any deformation."""
    xy,coeff,segment,adj=polygon(item,interval)
    mid=(xy+xy[adj])*.5
    nearby=cKDTree(xy).sparse_distance_matrix(cKDTree(mid),radius+interval,output_type="coo_matrix")
    a,b=nearby.row,nearby.col
    eligible=(segment[a]!=segment[b])&(a!=adj[b])
    a,b=a[eligible],b[eligible]
    vector=xy[adj[b]]-xy[b]
    d=xy[a]-xy[b]
    t=(d*vector).sum(1)/np.maximum((vector*vector).sum(1),1e-9)
    t=t.clip(0,1)
    d-=vector*t[:,None]
    dist=np.linalg.norm(d,axis=1)
    close=(dist<radius)&(dist>1e-6)
    a,b,t,dist,d=a[close],b[close],t[close],dist[close],d[close]
    diff=coeff[a]-coeff[b].multiply((1.-t)[:,None])-coeff[adj[b]].multiply(t[:,None])
    return Neighbors(diff.tocsr(),np.maximum(dist,.017),d/dist[:,None])


def restrict(item,loops,pred,*,name="aligned",limit=.69,passes=5,interval=8.):
    x,adj=edges(loops)
    systems=[links(x,adj,c,CONFIG[name]) for c in (0,1)]
    near=neighbors(item,interval)
    for iteration in range(passes+1):
        moves=np.stack([spsolve(matrix,pred[:,:,c]) for c,matrix in enumerate(systems)],axis=2)
        risk=near.risk(moves,limit)
        take=risk>1.
        if not take.any() or iteration==passes:
            return moves
        # Add a local quadratic penalty on excessive differences. Coordinates
        # away from these pairs retain the original observation and line costs.
        z=near.matrix[take]
        strength=np.clip(risk[take]**2,1.,2000.)*(.55*(1.8**iteration))
        penalty=(z.T@z.multiply(strength[:,None])).tocsc()
        systems=[s+penalty for s in systems]
    raise AssertionError("iteration count")


def test(root,section,epoch,prior,n):
    previous=read(root/"motion"/prior/"index.json")["records"]
    difficult={q["id"]:q["amount"] for q in previous if q["amount"]<1}
    selected=set(sorted(difficult,key=difficult.get)[:n])
    start=monotonic()
    report=Counter()
    gains=[]
    for key,loops,d in samples(root,section,epoch):
        if key not in selected:
            continue
        loops,d=native(loops,d)
        s=ContourSet.read(loops)
        refined=restrict(s,loops,d)
        reason,obs=measure(s,quantize(refined))
        report[reason or "pass"]+=1
        if obs:
            gains.append(obs["area"]["700"])
        if difficult[key]==0:
            print(key,reason,obs,flush=True)
    print(len(selected),report,round(np.mean(gains),4),round(monotonic()-start,1),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("prior")
    p.add_argument("--limit",default=96,type=int)
    a=p.parse_args()
    test(a.root,a.section,a.epoch,a.prior,a.limit)
