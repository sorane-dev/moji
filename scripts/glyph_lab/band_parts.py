"""Reopen a retrieved group and transfer only coherent subsets of its strokes.

The whole-group search supplies candidate shapes. Assign corresponding pen
paths geometrically, try each match independently, and try the residual
group once with the already matching strokes unchanged. Preserve exact text
and order outside a change. Every attempt gets a fresh production audit.
"""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.optimize import linear_sum_assignment

from band_review import GROUP, examine
from catalogue_quality import baseline,config
from comparison import read
from metrics import save_json
from prepare import digest

BLOCK=128
DIST=14.


def path(pen):
    t=pen.split(":")
    if t[0]=="99" or len(t)<7 or len(t)%2==0:
        raise ValueError("not an explicit stroke")
    xy=np.array(t[3:],float).reshape(-1,2)
    u=np.linspace(0,1,9)[:,None,None]
    if int(t[0])%100 in (3,4,7):
        cumulative=np.cumsum([0,*np.linalg.norm(np.diff(xy,axis=0),axis=1)])
        grid=cumulative[-1]*u.ravel()
        return np.column_stack([np.interp(grid,cumulative,row) for row in xy.T])
    pts=xy[None]
    for _ in range(len(xy)-1):
        pts=(1.-u)*pts[:,:-1]+u*pts[:,1:]
    return pts[:,0]


def align(old,new):
    a,b=[np.stack([path(pen) for pen in pens]) for pens in (old,new)]
    delta=np.linalg.norm(a[:,None]-b[None,:],axis=3)
    cost=delta.mean(-1)*.65+delta.max(-1)*.35
    i,j=linear_sum_assignment(cost)
    return [(int(x),int(y)) for x,y in zip(i,j,strict=True) if cost[x,y]<DIST]


def pieces(row):
    left=row["original"].split("$")
    right=row["candidate"].split("$")
    idx=row["query"]["idx"]
    start=min(idx)
    count=len(right)-len(left)+len(idx)
    old=[left[k] for k in idx]
    new=right[start:start+count]
    if (not new or idx!=sorted(set(idx)) or
        [p for i,p in enumerate(left) if i not in idx]!=right[:start]+right[start+count:]):
        raise ValueError("ambiguous transfer boundary")
    pairs=align(old,new)
    def trial(before,after,kind):
        remove=[idx[j] for j in before]
        add=[new[k] for k in after]
        kept=[p for k,p in enumerate(left) if k not in remove]
        pos=min(remove)
        program="$".join(kept[:pos]+add+kept[pos:])
        if program in (row["candidate"],row["original"]):
            return None
        v={k:row[k] for k in ("i","id","original","match","donor","group")}
        return dict(v,query=dict(row["query"],idx=remove),candidate=program,
                    transform=kind,group_size=[len(old),len(new)],approved=False)
    for j,k in pairs:
        yield trial([j],[k],"matched")
    unpaired=[j for j in range(len(old)) if not any(t==j for t,_ in pairs)]
    extra=[j for j in range(len(new)) if not any(t==j for _,t in pairs)]
    if unpaired and extra and pairs:
        yield trial(unpaired,extra,"residual")
    # Retain one probable stable stroke, replacing all the others as a unit.
    if len(new)>2 and len(old)>2:
        for keep,other in pairs:
            yield trial([j for j in range(len(old)) if j!=keep],
                    [k for k in range(len(new)) if k!=other],"retain")


def candidates(rows):
    attempted=set()
    for row in rows:
        if row["approved"] or not row["basic"] or not row["visibly"]:
            raise ValueError("uncontrolled donor")
        for v in pieces(row):
            if v is not None:
                key=(v["i"],v["candidate"])
                if key not in attempted:
                    attempted.add(key)
                    yield v


def study(root,folder,sections):
    path=root/GROUP/folder/"audit"
    path.mkdir(parents=True,exist_ok=True)
    start=monotonic()
    base=root/"catalogue/complete/reading/report.json"
    cfg={"sources":{name:digest(root/GROUP/name) for name in sections},
        "report":digest(base),"threshold":DIST,"tools":config()}
    origin=baseline(root)["rows"]
    initial=read(base)["rows"]
    subset=list(candidates(r for x in sections for r in read(root/GROUP/x)["rows"]))
    print("partial hypotheses",len(subset),flush=True)
    out=[]
    for j in range(0,len(subset),BLOCK):
        group=subset[j:j+BLOCK]
        dest=path/f"trial-{j:05}.json"
        if not dest.exists():
            rows=examine(group,origin,initial)
            tmp=dest.with_suffix(".tmp")
            save_json(tmp,dict(config=cfg,rows=rows))
            tmp.replace(dest)
        cache=read(dest)
        if (cache["config"]!=cfg or [(v["id"],v["candidate"]) for v in group]!=
            [(v["id"],v["candidate"]) for v in cache["rows"]]):
            raise ValueError("changed donor group")
        out.extend(v for v in cache["rows"] if v["basic"] and v["visibly"])
        if j%(BLOCK*5)==0:
            print(j,len(out),round(monotonic()-start,1),flush=True)
    save_json(path/"review.json",dict(config=cfg,rows=out,total=len(subset)))
    print("eligible hypotheses",len(out),len(set(v["i"] for v in out)),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("folder")
    p.add_argument("sections",nargs="+")
    a=p.parse_args()
    study(a.root,a.folder,a.sections)
