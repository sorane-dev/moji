"""Conventional winding, clean cubic contours, and optional text-size cut.

The only evidence available to the fitter is the thirteen requested masks.
A rejected primary outline may be reinitialized from the unlabelled 512 image
and five observed sizes. Disagreements remaining in the print master are
reported. A separate explicitly selected optical cut can relax the ink loss.
"""
from io import BytesIO

import numpy as np
from canvas_fit import raw_font
from endpoint_fit import clear, smooth
from geometry_fit import choose, invalid
from joint_fit import take
from optical_local import localize
from optical_text import PANELS,TEXT,compare,improve
from outline_cleanup import PANELS as FIVE
from preflight import CHECK,certify,pack
from press_study import sweep

SIZES=tuple(sorted(PANELS))
PRINT_LIMIT=.0016
TEXT_LIMIT=.010
REFINE_ROUNDS=18


def alternate(root,targets):
    from peer_retry import restore
    from rescan_study import project
    from transfer_net import Peer

    batch,_,_,_=project(root,targets[512],workers=1,reader_class=Peer,label="peer1")
    return restore(batch["paths"][0],{s:targets[s][0] for s in FIVE})


def summary(path,obs):
    stats=compare(path,obs)[1]
    return {"missing":[s for s,row in stats.items() if row["changed"] or row["overflow"]],
            "lost":[s for s,row in stats.items() if row["lost"]],
            "native":stats[512]["iou"]}


def allowed(before,after):
    return (set(after["missing"])<=set(before["missing"]) and set(after["lost"])<=set(before["lost"])
        and after["native"]>=before["native"]-PRINT_LIMIT)


def recover(root,original,obs,candidate=None):
    """Repair a rejected fit. No selection by glyph identity or Unicode."""
    before=summary(original,obs)
    for name in ("repaired","alternate"):
        if name=="repaired":
            if candidate is None:
                continue
            start=candidate
        else:
            start=alternate(root,obs)
        baseline=summary(start,obs)
        if allowed(before,baseline) and clear(start) and certify(start):
            return start,{"method":name,"before":before,"after":baseline}
        for width in (1.,0.,3.,6.):
            info,p=improve(start,obs,span=width,coefficient=.06,smooth=.2,limit=.08,rounds=15)
            if info["misses"]>len(before["missing"]):
                continue
            if not clear(p):
                corrected=choose(p,SIZES)
                if not corrected:
                    continue
                p=corrected["path"]
            outcome=summary(p,obs)
            if allowed(before,outcome) and clear(p) and certify(p):
                return p,{"method":name,"width":width,"before":before,"after":outcome}
    raise ValueError("no safe closed drawing within optical budget")


def fit(root,batch,obs,*,cached=None):
    n=len(batch["paths"])
    if set(obs)!=set(PANELS) or any(v.shape!=(n,s,s) for s,v in obs.items()):
        raise ValueError("incomplete images")
    indices=invalid(batch)
    if cached is not None and list(cached)!=indices:
        raise ValueError("geometry cache out of order")
    paths=batch["paths"].copy()
    actions={}
    for j,i in enumerate(indices):
        row=cached[i] if cached is not None else choose(batch["paths"][i],SIZES)
        data=take(obs,[i])
        if row and row["valid"] and not any(row["misses"]):
            p=row["path"]
            action={"method":row["kind"]}
            if not allowed(summary(batch["paths"][i],data),summary(p,data)):
                p,action=recover(root,batch["paths"][i],data,p)
        else:
            p,action=recover(root,batch["paths"][i],data,row.get("path") if row else None)
            print("recovered",i,action,flush=True)
        paths[i]=p
        actions[i]=action
        if (j+1)%50==0:
            print("geometry",j+1,len(indices),flush=True)
    if indices:
        trial=pack([paths[i] for i in indices])
        failed=sweep(BytesIO(raw_font(trial)),len(indices),sizes=CHECK)
        for position in sorted(failed):
            i=indices[position]
            row=choose(batch["paths"][i],SIZES,require_display=True)
            p,action=recover(root,batch["paths"][i],take(obs,[i]),row["path"] if row else None)
            paths[i]=p
            actions[i]=dict(action,zoom=failed[position])
            print("display",i,action,flush=True)
    final,extra=smooth(pack(paths),SIZES)
    for i,edit in extra.items():
        actions.setdefault(i,{})["endpoint"]=edit
    for i in actions:
        data=take(obs,[i])
        if not allowed(summary(batch["paths"][i],data),summary(final["paths"][i],data)):
            raise ValueError(f"altered measurement in clean export, position {i}")
    return final,actions


def optical(start,obs):
    before=summary(start,obs)
    if not before["missing"] or not set(before["missing"])<=set(TEXT):
        return start,None
    for width,c,smoothness in [(1.25,.05,.65),(3.,.08,1.),(2.,.08,1.)]:
        a,p=improve(start,obs,scales=TEXT,span=width,coefficient=c,smooth=smoothness,
                    limit=.75,rounds=25)
        if a["misses"]:
            continue
        b,q=improve(p,obs,span=1.,coefficient=.06,smooth=.2,limit=.08,rounds=14)
        if b["misses"] or b["native"]<before["native"]-TEXT_LIMIT or not clear(q):
            continue
        result,steps=localize(q,obs,rounds=REFINE_ROUNDS,width=24)
        after=summary(result,obs)
        if not after["missing"] and clear(result) and certify(result):
            return result,{"width":width,"coefficient":c,"before":before,"after":after,"steps":steps}
    return start,None


def text_fit(batch,obs):
    from canvas_fit import grade
    from dense_fit import emit
    from dense_study import DENSE

    ink,_,clip=emit(batch,SIZES,DENSE,False)
    paths=batch["paths"].copy()
    indices=np.flatnonzero(grade(obs,ink,clip)[0].any(1))
    actions={}
    for i in indices.tolist():
        p,action=optical(paths[i],take(obs,[i]))
        if action:
            paths[i]=p
            actions[i]=action
            print("text",i,action["after"],flush=True)
    return pack(paths),actions
