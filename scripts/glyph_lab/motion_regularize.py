"""Estimate a coherent vector deformation using the learned movement as observations.

Minimize the deviation from predicted offsets with a smoothness cost on
nearby nodes and a one-dimensional cost across collinear edges. Never round
or snap the original points, and never consult a desired target at inference.
"""
from dataclasses import dataclass
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve


@dataclass(frozen=True)
class Profile:
    near:float
    axis:float
    shared:float
    travel:float=0.


CONFIG={
    "none":Profile(0.,0.,0.),
    "equal":Profile(.6,50.,0.),
    "lattice":Profile(.8,60.,14.),
    "space":Profile(.3,25.,5.,.16),
    "wide":Profile(1.8,200.,70.,.28),
    "aligned":Profile(.63,100.,14.,.22),
    "protected":Profile(3.,250.,75.,3.),
    "close":Profile(1.,175.,25.,1.25),
}


def edges(loops):
    pos=[]
    ends=[]
    start=0
    for t,p in loops:
        line=p[t==1]
        pos.append(line)
        end=start+len(line)
        ends.extend([*range(start+1,end),start])
        start=end
    x=np.concatenate(pos)
    return x,np.array(ends)


def links(x,adj,axis,cfg):
    """For each coordinate build the Hessian of the shared-displacement loss."""
    start=np.arange(len(x))
    d=np.abs(x-x[adj])
    length=np.linalg.norm(d,axis=1)
    across=d[:,1-axis]
    normal=d[:,axis]
    # High cost on normal drift of long aligned edges.
    evidence=np.minimum(1.,across/14.)*np.exp(-(normal/(.4+.012*across))**2)
    close=cfg.near*(21./np.maximum(1.,length))**1.7
    penalty=cfg.axis*evidence+close
    first,second=start,adj
    if cfg.shared:
        active=np.maximum(evidence,evidence[np.argsort(adj)])
        keep=np.flatnonzero(active>.3)
        order=keep[np.argsort(x[keep,axis],kind="stable")]
        a,b=order[:-1],order[1:]
        diff=x[a,axis]-x[b,axis]
        pairing=cfg.shared*np.exp(-(diff/1.8)**2)*np.minimum(active[a],active[b])
        take=pairing>.005
        first=np.r_[first,a[take]]
        second=np.r_[second,b[take]]
        penalty=np.r_[penalty,pairing[take]]
    if cfg.travel:
        # A short displacement may otherwise fold a serif into a nearby edge.
        from scipy.spatial import cKDTree
        pairs=cKDTree(x).query_pairs(40.,output_type="ndarray")
        a,b=pairs.T
        take=(adj[a]!=b)&(adj[b]!=a)
        first=np.r_[first,a[take]]
        second=np.r_[second,b[take]]
        radius=np.linalg.norm(x[a[take]]-x[b[take]],axis=1)
        penalty=np.r_[penalty,cfg.travel*(13./np.maximum(radius,2.))**2]
    m=np.bincount(first,penalty,minlength=len(x))+np.bincount(second,penalty,minlength=len(x))
    return coo_matrix((np.r_[-penalty,-penalty,1.+m],
                      (np.r_[first,second,start],np.r_[second,first,start])),shape=(len(x),len(x))).tocsc()


def massage(loops,deltas,name):
    if name=="none":
        return deltas
    cfg=CONFIG[name]
    x,next_id=edges(loops)
    if x.shape!=deltas.shape or not np.isfinite(deltas).all():
        raise ValueError("unpaired motion")
    return np.stack([spsolve(links(x,next_id,c,cfg),deltas[:,c]) for c in (0,1)],axis=1)


def vector(loops,deltas,name,blend=1.):
    from motion_study import moved, path

    points=massage(loops,deltas,name)
    result=[]
    start=0
    for loop in loops:
        end=start+np.count_nonzero(loop[0]==1)
        result.append(path(loop,moved(loop,points[start:end],0.,blend)))
        start=end
    if len(deltas)!=start:
        raise ValueError("incorrect motion length")
    return "".join(result)


def separate(batch,deltas):
    j=k=0
    for n in batch.counts:
        loops=batch.contours[j:j+n]
        size=sum(np.count_nonzero(t==1) for t,p in loops)
        yield loops,deltas[k:k+size]
        k+=size
        j+=n
    if k!=len(deltas):
        raise ValueError("wrong number of displacements")


def outlines(batch,delta,name,blend=1.):
    return [vector(loops,d,name,blend) for loops,d in separate(batch,delta)]


def tilt(before,after,threshold=32.):
    """Absolute angular change on long horizontal and vertical edges."""
    p,n=edges(before)
    q,_=edges(after)
    if p.shape!=q.shape:
        raise ValueError("changed topology")
    u,v=p[n]-p,q[n]-q
    mask=(np.linalg.norm(u,axis=1)>=threshold)&(np.min(abs(u),axis=1)<.45)
    cross=u[:,0]*v[:,1]-u[:,1]*v[:,0]
    angle=np.rad2deg(np.arctan2(abs(cross),np.sum(u*v,axis=1)))
    return angle[mask]
