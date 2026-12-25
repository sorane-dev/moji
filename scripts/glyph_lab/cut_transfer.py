"""Use image-only predictions to edit a starting GJ design.

Freeze the proposed position, side and donors first. Use the existing GJ
drawing only to decide which ink can be replaced without moving unrelated
strokes. An existing reference can never be split or deleted.
"""
import argparse
from collections import defaultdict
from pathlib import Path
from time import monotonic

from band_dictionary import Dictionary, GROUP, bounds
from band_fit import replace
from band_predict import seed
from band_refine import BINARY, STEPS, project
from band_search import STEP
from comparison import read
from cut_match import rank
from highres import images
from metrics import save_json
from prepare import digest

SOURCE="reading"


def register(original,boxes,predicted,margin):
    axis=predicted["axis"]
    side=predicted["flip"]
    pos=(200.-predicted["span"]) if side else predicted["span"]
    outside=[j for j,b in enumerate(boxes) if (b[axis]+b[axis+2])*.5<pos]
    if not outside or len(outside)==len(boxes):
        return
    s=set(outside)
    indices=[i for i in range(len(boxes)) if (i in s)!=bool(side)]
    if len(indices)<2 or any(original[j].startswith("99:") for j in indices):
        return
    left=max(b[axis+2] for j,b in enumerate(boxes) if j in s)
    right=min(b[axis] for j,b in enumerate(boxes) if j not in s)
    if max(left-pos,pos-right)>margin:
        return
    return dict(predicted,idx=indices,gap=round(right-left,3))


def candidates(net,queries,rows,programs,deps,*,margin=13.,limit=3):
    acc=defaultdict(dict)
    parts={}
    for item in queries:
        i=item["i"]
        if rows[i]["cursive"] or item["likely"]<.08:
            continue
        proposals=rank(item,net,"counted")
        if i not in parts:
            p=programs[i].split("$")
            parts[i]=(p,[bounds(k,deps) for k in p])
        q=register(*parts[i],item["query"],margin)
        if not q:
            continue
        for k,(score,j) in enumerate(proposals[:4]):
            band=net.entries[j]
            if len(band["idx"])>len(q["idx"])+3:
                continue
            match=next(v[2] for v in item["combined"] if v[0]==j)
            if match<.7 or score<.805:
                continue
            donor=net.prog[band["master"]]
            line=replace(programs[i],q,donor,band)
            if not line or line==programs[i]:
                continue
            if any(not -14.5<float(v)<214.5 for p in line.split("$") if not p.startswith("99:")
                   for v in p.split(":")[3:]):
                continue
            candidate=dict(query=q,donor=net.ids[band["master"]]["id"],group=j,match=match,
                likely=item["likely"],ranks={"counted":k},retrieval={"counted":score},
                candidate=line,id=rows[i]["id"],i=i,original=programs[i],approved=False)
            if line not in acc[i] or acc[i][line]["retrieval"]["counted"]<score:
                acc[i][line]=candidate
    result=[]
    for i,cases in acc.items():
        key=lambda r:r["retrieval"]["counted"]
        pool=sorted(cases.values(),key=key,reverse=True)
        result.append((i,pool[:limit]))
    return sorted(result,key=lambda pair:(-pair[1][0]["retrieval"]["counted"],pair[0]))


def run(root,folder,name,*,limit=3,margin=13.,threads=2):
    doc=folder/"search-gj-ref.json"
    frozen=read(doc)
    file=root/GROUP/name
    file.mkdir(exist_ok=True)
    net=Dictionary(root)
    rows,programs,deps,token=seed(root,SOURCE)
    if (frozen["config"]["donors"]!=digest(root/GROUP/"dictionary.json") or
        frozen["config"]["images"]!=digest(root/"gj/manifest.json") or
        frozen["config"]["count"]!=len(rows) or threads<1 or limit<1):
        raise ValueError("uncontrolled GJ inputs")
    data=candidates(net,frozen["rows"],rows,programs,deps,margin=margin,limit=limit)
    cfg=dict(base=token,inputs=digest(doc),limit=limit,margin=margin,solver=digest(BINARY),steps=list(STEPS))
    ids=[r[0] for r in data]
    start=monotonic()
    plan=dict(config=cfg,selection=ids)
    first=file/"schedule.json"
    if not first.exists():
        save_json(first,plan)
    elif read(first)!=plan:
        raise ValueError("different retrieval schedule")
    raw=images(root/"gj","ref",128)
    print("images",len(ids),"queries",sum(len(v) for _,v in data),flush=True)
    for j in range(0,len(data),STEP):
        dest=file/f"trial-{j:05}.json"
        select=ids[j:j+STEP]
        if dest.exists():
            old=read(dest)
            if old["config"]!=cfg or old["indices"]!=select:
                raise ValueError("inputs changed")
            continue
        proposals=project(select,[v for _,v in data[j:j+STEP]],net,raw,deps,widths=True,threads=threads)
        pending=dest.with_suffix(".tmp")
        save_json(pending,dict(config=cfg,indices=select,rows=proposals))
        pending.replace(dest)
        if j%(5*STEP)==0 or j+STEP>=len(data):
            print(name,j+len(select),len(ids),round(monotonic()-start,1),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("name")
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--limit",type=int,default=3)
    p.add_argument("--margin",type=float,default=13.)
    a=p.parse_args()
    run(a.root,a.folder,a.name,threads=a.threads,limit=a.limit,margin=a.margin)
