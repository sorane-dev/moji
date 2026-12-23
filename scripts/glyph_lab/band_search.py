"""Batch image-guided KAGE transfers. Keep both good and rejected attempts.

The shortlist is scored from donor/query images. Full independent font
audits follow separately. No CFF templates are used during registration.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from time import monotonic

import numpy as np
from band_dictionary import Dictionary,GROUP
from band_fit import replace,rank
from band_predict import seed
from band_refine import BINARY,project,STEPS
from comparison import read
from fidelity import Master
from highres import ACGJM,images
from metrics import save_json
from prepare import digest
from scale_data import teach

SOURCE="reading"
STEP=12
THRESHOLD=.82
FAMILIES=("combined","raw","ensemble","reference","projected")
SCHEDULE=(5.,4.,3.,2.,1.5,1.,.7,.5,.3)


def suggest(records,net,programs,*,methods,depth,limit,threshold):
    picks=defaultdict(dict)
    for item in records:
        q=item["query"]
        i=item["i"]
        if q["idx"]!=sorted(set(q["idx"])):
            raise ValueError("incorrect source positions")
        for method in methods:
            for place,(j,score,sim) in enumerate(item[method][:depth]):
                band=net.entries[j]
                weak=sim<threshold and (method=="raw" or score<.82 or sim<.74)
                if weak or len(band["idx"])>len(q["idx"])+2:
                    continue
                draft=replace(programs[i],q,net.prog[band["master"]],band)
                if not draft or draft==programs[i]:
                    continue
                row=picks[i].setdefault(draft,dict(query=q,group=j,donor=net.ids[band["master"]]["id"],
                    match=sim,shift=[0.]*4,candidate=draft,ranks={},retrieval={}))
                row["ranks"][method]=place
                row["retrieval"][method]=score
    def key(row):
        q=row["query"]
        band=net.entries[row["group"]]
        saving=len(q["idx"])-len(band["idx"])
        support=sum(1/(1+p) for p in row["ranks"].values())
        confidence=row["match"]+.032*support
        appeal=confidence+.018*min(saving,7)+.002*len(q["idx"])
        return appeal
    result=[]
    for i,group in picks.items():
        best=sorted(group.values(),key=key,reverse=True)
        # Avoid spending all of a character's search on nearly identical cuts.
        used=defaultdict(int)
        selected=[]
        for row in best:
            q=row["query"]
            j=(q["axis"],q["flip"],row["donor"])
            if used[j]>=2:
                continue
            selected.append(row)
            used[j]+=1
            if len(selected)==limit:
                break
        if selected:
            result.append((i,selected,key(selected[0])))
    result.sort(key=lambda a:(-a[2],a[0]))
    return result


def run(root,name,section,epoch,methods,*,depth=4,limit=6,width=3,threshold=THRESHOLD,
        first=0,last=None,widths=True,align=False,threads=2):
    path=root/GROUP/name
    path.mkdir(parents=True,exist_ok=True)
    q,programs,deps,token=seed(root,SOURCE)
    raw=images(root/"gj","ref",128)
    net=Dictionary(root)
    search=root/GROUP/section/f"check-{epoch:03}"/f"gj-{SOURCE}.json"
    doc=read(search)
    if (doc["source"]!=token or doc["dictionary"]!=digest(root/GROUP/"dictionary.json")
        or doc["subset"]!=digest(root/"gj/manifest.json") or
        any(q[r["i"]]["id"]!=r["id"] or q[r["i"]]["cursive"] for r in doc["rows"])):
        raise ValueError("search cohort mismatch")
    cfg=dict(inputs=digest(search),base=token,depth=depth,limit=limit,width=width,
             threshold=threshold,methods=list(methods),widths=widths,align=align,
             solver=digest(BINARY),steps=list(STEPS),schedule=list(SCHEDULE))
    dataset=suggest(doc["rows"],net,programs,methods=methods,depth=depth,limit=limit,threshold=threshold)
    ids=[i for i,_,_ in dataset]
    header=path/"schedule.json"
    plan=dict(config=cfg,selection=ids)
    if header.exists() and read(header)!=plan:
        raise ValueError("job configuration changed")
    if not header.exists():
        save_json(header,plan)
    start=monotonic()
    if first%STEP or first<0:
        raise ValueError("unaligned start")
    print("cases",len(ids),"variants",sum(len(x[1]) for x in dataset),flush=True)
    for j in range(first,len(ids) if last is None else min(last,len(ids)),STEP):
        file=path/f"trial-{j:05}.json"
        part=dataset[j:j+STEP]
        indices=[k for k,_,_ in part]
        if file.exists():
            data=read(file)
            if data["config"]!=cfg or data["indices"]!=indices:
                raise ValueError("inconsistent registered block")
            continue
        pool=[x for _,x,_ in part]
        if align:
            ref=teach(Master(ACGJM,[q[k] for k in indices]),128)
            candidates=rank(net,pool,[programs[i] for i in indices],ref,deps,rounds=SCHEDULE,width=width)
            for before,after in zip(pool,candidates,strict=True):
                for row in after:
                    prev=next(x for x in before if x["query"]==row["query"] and x["group"]==row["group"])
                    row.update(ranks=prev["ranks"],retrieval=prev["retrieval"])
        else:
            candidates=[x[:width] for x in pool]
        result=project(indices,candidates,net,raw,deps,widths=widths,threads=threads)
        for k,rows in zip(indices,result,strict=True):
            for v in rows:
                v.update(id=q[k]["id"],i=k,original=programs[k],approved=False)
        tmp=file.with_suffix(".tmp")
        save_json(tmp,dict(indices=indices,config=cfg,rows=result))
        tmp.replace(file)
        print(name,j+len(part),len(ids),round(monotonic()-start,1),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("name")
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("--methods",nargs="+",choices=FAMILIES,default=["combined","raw"])
    p.add_argument("--depth",type=int,default=4)
    p.add_argument("--limit",type=int,default=6)
    p.add_argument("--width",type=int,default=3)
    p.add_argument("--threshold",type=float,default=THRESHOLD)
    p.add_argument("--first",type=int,default=0)
    p.add_argument("--last",type=int)
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--align",action="store_true")
    p.add_argument("--standard",action="store_true")
    a=p.parse_args()
    run(a.root,a.name,a.section,a.epoch,a.methods,depth=a.depth,limit=a.limit,width=a.width,
        threshold=a.threshold,first=a.first,last=a.last,align=a.align,widths=not a.standard,threads=a.threads)
