"""Repair only identified failures; keep one common movement for short adjoining segments."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import tempfile

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from comparison import read
from motion_adapt import MODELS,merged,components
from motion_cases import load_face
from motion_data import FOLDER
from motion_font import build
from motion_geometry import SCALE,ContourSet,quantize
from motion_local import restrict
from motion_select import native,unpack,store,write,measure
from motion_verify import controls,read_outline
from outline_health import valid
from prepare import digest

TEST=(700,300,500,600,550,650,350,450)
REMEDIES=(
    ("aligned",.65,6.),
    ("close",.60,6.),
    ("protected",.52,5.),
    ("protected",.35,4.),
)


def group(item,delta,radius,*,cusps=False):
    """Tying a group leaves all relative coordinates inside that group unchanged."""
    if radius==0 and not cusps:
        return delta
    n=len(delta)
    a=np.arange(n)
    b=item.handles[item.segments[:,-1]]
    length=np.linalg.norm(item.base[item.segments[:,0]]-item.base[item.segments[:,-1]],axis=1)
    take=length<=radius*SCALE
    if cusps:
        # When a very short handle points behind the chord even a small
        # differential shift can create a loop near the endpoint. Preserve the
        # full segment there, irrespective of its chord length.
        p,q,r,s=item.base[item.segments].transpose(1,0,2)
        for handle in (q-p,s-r):
            backwards=np.sum(handle*(s-p),axis=1)<0
            take|=backwards & (np.linalg.norm(handle,axis=1)<3*SCALE)
    adj=coo_matrix((np.ones(take.sum()),(a[take],b[take])),(n,n))
    count,ids=connected_components(adj,directed=False)
    if delta.ndim!=3 or delta.shape[-1]!=2:
        raise ValueError('expected a pair of coordinates per motion vector')
    sums=np.zeros((count,*delta.shape[1:]))
    np.add.at(sums,ids,delta)
    return (sums/np.bincount(ids)[:,None,None])[ids]


def test_font(item,moves,folder,grid):
    path=folder/"test.otf"
    build(path,[(item,moves)])
    f,idx=load_face(path,[0])
    for w in grid:
        f.set_var_design_coords([w])
        xy,t,e=read_outline(f,idx[0])
        if not np.array_equal(t,item.tags) or tuple(np.cumsum(item.loop_sizes)-1)!=e:
            return False
        # Some near-tangent curves only intersect very close to their endpoints.
        for count in (40,128,512,1024) if w%25==0 else (40,128,512):
            if not valid(item.health(xy,count)):
                return False
    return True


def fix(task):
    key,ls,d,prior,old,failures,step=task
    ls,d=native(ls,d)
    item=ContourSet.read(ls)
    sources={}
    grid=tuple(dict.fromkeys([*sorted(failures),*TEST,*range(300,701,step)]))
    settings=REMEDIES
    if old["amount"]==1.:
        settings=(("prior",0.,0.),*settings)
    with tempfile.TemporaryDirectory() as tmp:
        for amount in (1.,.94,.87,.78,.66,.52,.40,.30):
            for name,limit,interval in settings:
                if name not in sources:
                    sources[name]=(prior/[SCALE,-SCALE] if name=="prior" else
                        restrict(item,ls,d,name=name,limit=limit,interval=interval))
                for radius,cusps in ((0.,False),(0.,True),(3.,True),(6.,True),(9.,True),
                                     (12.,True),(16.,True),(22.,True),(32.,True),(9.,False),(16.,False),(22.,False)):
                    if name=="prior" and not radius and not cusps:
                        continue
                    q=quantize(group(item,sources[name],radius,cusps=cusps),amount)
                    reason,info=measure(item,q,TEST)
                    if reason or not test_font(item,q,Path(tmp),grid):
                        continue
                    return key,dict(method=name,interval=interval,limit=limit,radius=radius,cusps=cusps,
                                 amount=amount,failed=old["failed"],**info),q
    raise ValueError("unable to restore intact contours for "+key)


def run(root,base,name,checks,workers,step,*,revisit=False):
    file,_,ids=controls(root,base)
    proposal=read(file.parent/"index.json")
    settings=dict(proposal["settings"])
    method=settings["method"]
    prior={r["id"]:r for r in proposal["records"]}
    old_deltas=unpack(file.parent,ids)
    affected={k:set() for k,t in prior.items() if t["amount"]==0. or (revisit and t["amount"]<1.)}
    evidence={}
    for filename in checks:
        f=file.parent/filename
        survey=read(f)
        if survey["source"]!=digest(file) or [v["id"] for v in survey["rows"]]!=ids:
            raise ValueError("unverified audit")
        for row in survey["rows"]:
            if row["errors"] or row["resegmented"]:
                affected.setdefault(row["id"],set()).update([*map(int,row["errors"]),*row["resegmented"]])
        evidence[filename]=digest(f)
    print("review",base,len(affected),sorted(affected),flush=True)
    if not affected:
        raise ValueError("nothing to repair")
    work=[(key,loops,delta,old_deltas[j],prior[key],affected[key],step)
          for j,(key,loops,delta) in enumerate(merged(root,method)) if key in affected]
    if len(work)!=len(affected):
        raise ValueError("missing glyph")
    dest=root/FOLDER/name
    dest.mkdir(exist_ok=True)
    corrected={}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for k,r,moves in pool.map(fix,work):
            print(k,r["method"],r["radius"],r["amount"],round(r["area"]["700"],4),flush=True)
            corrected[k]=(r,moves)
    records=[(k,*corrected.get(k,(prior[k],v))) for k,v in zip(ids,old_deltas,strict=True)]
    settings.update(parent=digest(file.parent/"index.json"),evidence=evidence,
                    controls_step=step,refined=sorted(corrected))
    if (dest/"index.json").exists() and read(dest/"index.json")["settings"]!=settings:
        raise ValueError("changed output")
    store(dest,records,settings)
    source=components(method)[0]
    write(root,dest,source,MODELS[source])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("base")
    p.add_argument("name")
    p.add_argument("checks",nargs="+")
    p.add_argument("--workers",type=int,default=3)
    p.add_argument("--step",type=int,default=5)
    p.add_argument("--revisit",action="store_true",help="also revisit previous attenuations")
    a=p.parse_args()
    run(a.root,a.base,a.name,a.checks,a.workers,a.step,revisit=a.revisit)
