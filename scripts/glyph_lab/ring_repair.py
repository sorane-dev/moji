"""Preserve clean rings during browser-aware intersection repair."""
from itertools import chain,islice

import numpy as np
import pathops
from canvas_fit import grade,measure
from endpoint_fit import clear
from geometry_fit import minimal,more,unique
from joint_fit import take
from knot_fit import native
from outline_cleanup import assemble,nudge,review,snapped,valid
from outline_lattice import rings
from preflight import certify,pack

MAX_VARIANTS=120
LOSS=.00075


def affected(path):
    groups=rings(path)
    idx=set()
    for focus in (False,True):
        row=review(pack([path]),1024,cubic=True,focus=focus)[0]
        if row["contours"]!=len(groups):
            return list(range(len(groups)))
        for field in ("self","degenerate","winding"):
            idx.update(row[field])
        for left,right in row["pairs"]:
            idx.update([left,right])
    return sorted(idx)


def splice(path,idx):
    source=rings(path)
    part=assemble([source[i] for i in idx])
    for key,trial in chain(minimal(part),more(part)):
        sub=rings(trial)
        if not sub:
            continue
        restored=[]
        for j,original in enumerate(source):
            if j not in idx:
                restored.append(original)
            elif j==idx[0]:
                restored.extend(sub)
        yield "ring-"+key,assemble(restored)
        if len(idx)==len(sub) and len(idx)>1:
            keep=source.copy()
            for i,change in zip(idx,sub,strict=True):
                keep[i]=change
            yield "unaltered-"+key,assemble(keep)


def variants(path):
    idx=affected(path)
    if idx:
        try:
            yield from splice(path,idx)
        except pathops.PathOpsError:
            pass
    for focus in (False,True):
        yield from islice(nudge(path,width=4,steps=1024,focus=focus,lengths=(1,2,3,5,7,11,16)),256)
    yield from minimal(path)
    yield from more(path)


def candidates(path):
    proposals=[]
    seen=set()
    stream=iter(unique(variants(path)))
    while batch:=list(islice(stream,32)):
        checked=[]
        for k,val in batch:
            tag=snapped(val)
            if tag not in seen:
                checked.append((k,val))
                seen.add(tag)
        if not checked:
            continue
        small=review(pack([p for k,p in checked]),96,cubic=True)
        proposals.extend(v for v,row in zip(checked,small,strict=True) if valid(row))
        if len(proposals)>=MAX_VARIANTS:
            break
    return proposals[:MAX_VARIANTS]


def rescue(subset,obs,web,*,preserve=False,steps=1024):
    paths=subset["paths"]
    before,old=grade(web,*measure(subset))
    old_ft,native_score=native(paths,obs,np.arange(len(paths)))
    if (not preserve and before.any()) or old_ft.any():
        raise ValueError("only restore previously correct measurements")
    proposals=[]
    for i,p in enumerate(paths):
        table=candidates(p)
        print("ring",i,len(table),flush=True)
        proposals.extend((i,k,v) for k,v in table)
    viable=[[] for _ in paths]
    for j in range(0,len(proposals),768):
        block=proposals[j:j+768]
        ids=np.asarray([r[0] for r in block])
        trial=pack([p for _,_,p in block])
        flags,quality=grade(take(web,ids),*measure(trial))
        matches=np.flatnonzero((flags<=before[ids]).all(1))
        if not len(matches):
            continue
        fail,fine=native([block[i][2] for i in matches],obs,ids[matches])
        for k,m in enumerate(matches):
            i,tag,p=block[m]
            shift=fine[k]-native_score[i]
            if fail[k] or shift < -LOSS or quality[m]<old[i]-LOSS:
                continue
            cost=float(shift+.25*(quality[m]-old[i])+np.sum(before[i]-flags[m]))
            viable[i].append((cost,tag,p))
    changes=[]
    for i,choices in enumerate(viable):
        answer=None
        for cost,tag,p in sorted(choices,key=lambda r:-r[0]):
            if clear(p,steps) and certify(p):
                answer={"price":cost,"kind":tag,"path":p}
                break
        changes.append(answer)
        print("recovered",i,answer["kind"] if answer else None,len(choices),flush=True)
    return changes
