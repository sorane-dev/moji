"""Re-rank competing, already controlled hypotheses on stroke integrity."""
import argparse
from collections import Counter
from pathlib import Path

from axis_detail import GROUP,STYLES,attribution,specification
from catalogue_build import pool_items,publish_local,repair,shortlist
from catalogue_pool import decide
from comparison import read
from metrics import save_json
from prepare import digest

CONTROL="trim"
RERANK="substitute"
STRICT="reading"
MODES=(CONTROL,RERANK,STRICT)


def protect(observation,strict=False):
    if set(observation)!=set(STYLES):
        raise ValueError("incomplete axes")
    for changes in observation.values():
        for k,n in changes.items():
            if k.startswith("counters_"):
                # Counter counts affect subpixel reading, but fewer counters
                # can be desirable. Keep a separate conservative scenario.
                if strict and n:
                    return False
            elif n>0:
                return False
    return True


def gather(root):
    origin,records,sources=pool_items(root,"complete",extended=True)
    records=[r for r in records if decide(r)["retained"] or repair(r)]
    inputs={"proposals":sources,"measurement":specification()}
    directory=root/GROUP
    p=directory/"portfolio.json"
    if not p.exists():
        results=attribution(root,records)
        save_json(p,{"spec":inputs,"observations":results})
    doc=read(p)
    if doc["spec"]!=inputs:
        raise ValueError("different families")
    for row,delta in zip(records,doc["observations"],strict=True):
        if row["id"]!=delta["id"] or row["candidate"]!=delta["candidate"]:
            raise ValueError("attribution out of order")
        row["local_intrinsic"]=delta["delta"]
    sources["axis"]=digest(p)
    return origin,sources,records


def choose(records):
    fixed=shortlist(records,recovery=True)
    seen={r["id"] for r in fixed}
    return fixed+[r for r in shortlist(records) if r["id"] not in seen]


def screen(records,mode):
    if mode not in MODES:
        raise ValueError("unknown criterion")
    pool=choose(records) if mode==CONTROL else records
    allowed=[r for r in pool if protect(r["local_intrinsic"],mode==STRICT)]
    return choose(allowed)


def run(root,modes):
    import copy
    marker,sources,records=gather(root)
    selected=choose(records)
    initial=read(marker.parent/"extended"/"proposals.json")
    if [(r["id"],r["candidate"]) for r in selected]!=[(r["id"],r["candidate"]) for r in initial["items"]]:
        raise ValueError("original selection changed")
    first={r["id"]:r["candidate"] for r in selected}
    groups={}
    for name in MODES:
        items=screen(records,name)
        changes={r["id"]:r["candidate"] for r in items}
        groups[name]={"excluded":sorted(set(first)-set(changes)),
            "replaced":sorted(k for k,v in changes.items() if first[k]!=v),
            "retained":len(items),"kinds":dict(Counter(r["kind"] for r in items))}
        print(name,len(items),groups[name]["excluded"],groups[name]["replaced"],flush=True)
        if name not in modes:
            continue
        note=" 1字ずつ書体の検査を行い、囲みの開き、接合部の隙間、輪郭の折り返しなどが増える変更を外しました。"
        if name==STRICT:
            note+=" 16・24・48・128pxで穴の数が変わるものも除外しました。"
        dest=marker.parent/name
        if not (dest/"proposals.json").exists():
            publish_local(root,dest,copy.deepcopy(items),marker,sources,extended=True,
                         note=note,heading="文選の全字検証を通した変更候補")
        result=read(dest/"summary.json")
        for style in STYLES:
            x,y=[result[s]["axes"][style] for s in ("before","after")]
            print(name,style,x["overall"],y["overall"],{k:round(y["scores"][k]-v,2)
                for k,v in x["scores"].items() if y["scores"][k]!=v},flush=True)
    save_json(root/GROUP/"selection.json",{"sources":sources,"groups":groups})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("modes",choices=MODES,nargs="+")
    a=p.parse_args()
    run(a.root,a.modes)
