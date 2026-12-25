"""Test all viable adjustments before ranking, including alternate transfers.

This is an optimization pass on the known design, not a new holdout.
Freeze the generated outline before testing the 35 + 6 raster conditions.
"""
import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

from axis_detail import attribution,specification
from axis_screen import protect
from band_guard import COMMON
from band_review import GROUP,score
from catalogue_pool import inspect_views,style_id
from catalogue_quality import baseline
from comparison import read
from fidelity import Master
from metrics import save_json
from outline import compile_otf
from prepare import digest
from scale_data import teach
from style_review import STYLES
from terminal_data import source

BLOCK=192


def eligible(root,sections):
    sources={}
    seen={}
    for name in sections:
        folder=root/GROUP/name/"audit"
        all_files=sorted(folder.glob("trial-*.json"))
        record=read(folder/"review.json")
        sources[name]=digest(folder/"review.json")
        n=0
        for file in all_files:
            data=read(file)
            if data["config"]!=record["config"]:
                raise ValueError("foreign transfer")
            for row in data["rows"]:
                n+=1
                if row["approved"]:
                    raise ValueError("unexpected approval")
                if not row["basic"] or not row["visibly"]:
                    continue
                k=row["i"],row["candidate"]
                if k not in seen:
                    seen[k]=dict(row,origins=[])
                if name not in seen[k]["origins"]:
                    seen[k]["origins"].append(name)
        expected=record["total"] if "total" in record else record["summary"]["proposals"]
        if n!=expected:
            raise ValueError("missing proposals")
    return sources,sorted(seen.values(),key=score,reverse=True)


def prescreen(items,rows,lines,deps,font):
    survivors=items
    sizes=sorted(COMMON)
    stats={}
    for style in STYLES:
        if not survivors:
            break
        name=style_id(style)
        labels=[rows[v["i"]] for v in survivors]
        if [v["id"] for v in survivors]!=[q["id"] for q in labels] or any(q["cursive"] for q in labels):
            raise ValueError("unexpected target")
        teacher=Master(font,labels)
        ref={s:teach(teacher,s) for s in sizes}
        payload={"glyphs":[t for v in survivors for t in (lines[v["i"]],v["candidate"])],
            "dependencies":deps,"weight":style[0],"gothic":style[1]}
        masks,_,over=compile_otf(payload,sizes)
        audit=[{} for _ in survivors]
        inspect_views(audit,name,ref if name=="400" else None,masks,over,structure=ref)
        keep=[]
        for row,control in zip(survivors,audit,strict=True):
            t=control["independent"][name]
            if all(not t[k] for k in ("lost","overflow","penalty","new_gap","unsupported","fall")):
                keep.append(row)
        survivors=keep
        stats[name]=len(survivors)
    return survivors,stats


def run(root,out,sections):
    start=monotonic()
    sources,records=eligible(root,sections)
    rows,lines,deps,font=source(root,"gj")
    current=read(root/"catalogue/complete/reading/report.json")["rows"]
    if any(row["original"]!=current[row["i"]]["program"] for row in records):
        raise ValueError("wrong initial program")
    base=baseline(root)
    if lines!=[v["program"] for v in base["rows"]]:
        raise ValueError("wrong comparison font")
    folder=root/GROUP/out/"audit"
    folder.mkdir(exist_ok=True,parents=True)
    cfg={"input":sources,"sizes":sorted(COMMON),"axes":specification()}
    print("eligible",len(records),len(set(q["i"] for q in records)),flush=True)
    accepted=[]
    totals=Counter()
    for j in range(0,len(records),BLOCK):
        chunk=records[j:j+BLOCK]
        file=folder/f"pre-{j:05}.json"
        if not file.exists():
            passed,stats=prescreen(chunk,rows,lines,deps,font)
            filtered=[]
            if passed:
                for q,axis in zip(passed,attribution(root,passed),strict=True):
                    if axis["id"]!=q["id"]:
                        raise ValueError("different attribution")
                    if protect(axis["delta"]):
                        filtered.append(dict(q,pre_axis=protect(axis["delta"],True)))
            stats["axis"]=len(filtered)
            stats["strict_axis"]=sum(v["pre_axis"] for v in filtered)
            pending=file.with_suffix(".tmp")
            save_json(pending,dict(config=cfg,rows=filtered,stats=stats))
            pending.replace(file)
        doc=read(file)
        if doc["config"]!=cfg:
            raise ValueError("changed evidence")
        accepted.extend(doc["rows"])
        totals.update(doc["stats"])
        print(j+len(chunk),len(accepted),len(set(v["id"] for v in accepted)),
            round(monotonic()-start,1),flush=True)
    save_json(folder/"review.json",dict(config=cfg,rows=accepted,summary=dict(totals)))
    print(dict(totals),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("out")
    p.add_argument("sections",nargs="+")
    a=p.parse_args()
    run(a.root,a.out,a.sections)
