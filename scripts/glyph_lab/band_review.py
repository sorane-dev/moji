"""Compare every registration to both its starting point and the catalogue."""
import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

from catalogue_quality import FACES,LINKS,NATURAL,TYPES,baseline,config,differences,execute
from comparison import read
from metrics import save_json
from prepare import digest

GROUP="bands"


def accept(base):
    # Gothic is a distinct design. Keep the same structural constraints,
    # and report overlap separately rather than using it as a fitting loss.
    return (all(base[k]["safe"] for k in FACES)
            and all(base[k]["iou"]>=0 for k in ("legacy","mincho"))
            and not any(base[k]["before"]=="HighConfidence" and base[k]["after"]!="HighConfidence"
                        for k in ("legacy","mincho")))


def score(row):
    v=row["variation"]
    y=v["mincho"]["iou"]
    p=v["legacy"]["iou"]
    saved=len(row["original"].split("$"))-len(row["candidate"].split("$"))
    return .5*(y+p)+.001*min(8,saved)-.006*v["legacy"]["p1_count"]


def examine(raw,old,initial):
    out=[]
    for start in range(0,len(raw),128):
        group=raw[start:start+128]
        checked=execute([(v["id"],v["candidate"]) for v in group])
        for item,new in zip(group,checked["rows"],strict=True):
            i=item["i"]
            if (item["original"]!=initial[i]["program"] or item["approved"] or
                old[i]["id"]!=initial[i]["id"] or item["id"]!=old[i]["id"]):
                raise ValueError("inconsistent base")
            verso=differences(initial[i],new)
            published=differences(old[i],new)
            out.append(dict(item,variation=verso,published=published,
                       basic=accept(verso) and accept(published),visibly=verso["mincho"]["iou"]>=.005,
                       safe=all(verso[k]["safe"] for k in FACES)))
    return out


def best(items):
    keep={}
    for row in items:
        if not row["basic"] or not row["visibly"]:
            continue
        i=row["i"]
        if i not in keep or score(keep[i])<score(row):
            keep[i]=row
    return sorted(keep.values(),key=score,reverse=True)


def failures(v):
    result=[]
    for k,g in v["variation"].items():
        if k!="gothic" and g["iou"]<0:
            result.append(k+"_iou")
        for label in (*TYPES,*LINKS,*NATURAL):
            if g[label]>0:
                result.append(k+"_"+label)
    return result


def compute(root,name,*,partial=False):
    folder=root/GROUP/name
    start=monotonic()
    parent=folder/"schedule.json"
    schedule=read(parent)
    old=baseline(root)["rows"]
    path=root/"catalogue/complete/reading/report.json"
    if digest(path)!=schedule["config"]["base"]:
        raise ValueError("stale starting font")
    initial=read(path)["rows"]
    out=folder/"audit"
    out.mkdir(exist_ok=True)
    cfg=dict(parent=digest(parent),tools=config())
    observations=[]
    viewed=[]
    for j,file in enumerate(sorted(folder.glob("trial-*.json"))):
        block=read(file)
        if block["config"]!=schedule["config"]:
            raise ValueError("different transfer")
        offset=int(file.stem.rsplit("-",1)[1])
        indices=block["indices"]
        if indices!=schedule["selection"][offset:offset+len(indices)]:
            raise ValueError("reordered sample")
        trial=out/file.name
        if not trial.exists():
            raw=[r for rows,i in zip(block["rows"],indices,strict=True) for r in rows]
            rows=examine(raw,old,initial)
            tmp=trial.with_suffix(".tmp")
            save_json(tmp,dict(config=cfg,inputs=digest(file),rows=rows))
            tmp.replace(trial)
        rows=read(trial)
        if rows["config"]!=cfg or rows["inputs"]!=digest(file):
            raise ValueError("changed search result")
        observations.extend(rows["rows"])
        viewed.extend(indices)
        if j%15==0:
            print(name,len(viewed),len(best(observations)),round(monotonic()-start,2),flush=True)
    if (not partial and viewed!=schedule["selection"]) or not observations:
        raise ValueError("unfinished or missing data")
    accepted=best(observations)
    report={"n":len(viewed),"proposals":len(observations),
            "basic":len(set(x["i"] for x in observations if x["basic"])),
            "wins":len(accepted),"safe":len(set(x["i"] for x in observations if x["safe"])),
            "mean":sum(v["variation"]["mincho"]["iou"] for v in accepted)/max(1,len(accepted)),
            "removed":sum(x["original"].count("$")-x["candidate"].count("$") for x in accepted),
            "p1":sum(x["variation"]["legacy"]["p1_count"] for x in accepted)}
    errors=Counter(k for program in observations for k in failures(program))
    print(name,report,errors.most_common(5),flush=True)
    print([v["id"] for v in accepted[:12]],flush=True)
    save_json(out/("interim.json" if partial else "review.json"),dict(config=cfg,rows=accepted,
                summary=report,indices=viewed,diagnostics=dict(errors)))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("names",nargs="+")
    p.add_argument("--partial",action="store_true")
    a=p.parse_args()
    for name in a.names:
        compute(a.root,name,partial=a.partial)
