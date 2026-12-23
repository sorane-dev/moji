"""Collect measured checks for the offline lab index, with provenance guards."""
import argparse
import json
from pathlib import Path

from comparison import read
from prepare import digest
from report_review import dense,measured,outline_checks,virtuals,panels


def display_test(out,doc):
    path=out/'display.json'
    if not path.exists():
        return None
    result=read(path)
    if (result['font']!=doc['font'] or result['glyphs']!=doc['glyphs']
        or (result['first'],result['last'],result['step'])!=(16,2048,1)
        or result['count']!=2033*doc['glyphs']):
        raise ValueError('display check refers to a different font or range')
    return result

COHORTS={
    "gj":"GJ 2,709字",
    "independent":"同一書体 A",
    "audit":"同一書体 B",
    "challenge":"同一書体 C",
    "reserve":"同一書体 D",
    "sealed":"同一書体 E",
}
LEVELS=(24,48,128,256)
BUDGETS=("peer1","q025","q050","q100","q125","q150","fixed24")
EXTRAS=("transfer","reserved","external","hidden","common")


def extract(doc):
    record={k:doc[k] for k in ("n","five","misses","lost","native")}
    for k in ("misses","lost"):
        record[k]=list(record[k])+[0]*(5-len(record[k]))
    count=record["n"]-record["five"]
    req=doc.get("requests",[0]*4)
    pixels=sum(s*s*n for s,n in zip(LEVELS,req,strict=True))
    if (len(record["misses"])!=5 or len(record["lost"])!=5 or
        not 0<=record["five"]<=record["n"] or
        not max(record["misses"])<=count<=sum(record["misses"]) or
        pixels!=doc.get("pixels",0) or any(x<0 or x>record["n"] for x in req)):
        raise ValueError("invalid acquisition scores")
    return dict(record,requests=req,pixels=pixels)


def cohorts(root):
    result={}
    for k,name in COHORTS.items():
        src=root/"peer-bridge"/k/"summary.json"
        if not src.exists() and k in ("reserve","sealed"):
            continue
        book=read(src)
        base=read(root/"peer-image"/k/"summary.json")
        values=book["results"].copy()
        if book["ordering"]!=base["ordering"]:
            raise ValueError("mixed evaluation groups")
        values["peer1"]=base["results"]["peer1"]
        if "fixed24" not in values:
            previous="peer-guard" if k=="audit" else "peer-retry"
            ref=read(root/previous/k/"summary.json")
            if ref["ordering"]!=book["ordering"]:
                raise ValueError("different comparison cohort")
            values["fixed24"]=ref["results"]["fixed24"]
        rows={p:extract(values[p]) for p in BUDGETS if p in values}
        n=rows["peer1"]["n"]
        for option,scores in rows.items():
            expected=0 if option=="peer1" else n if option=="fixed24" else round(int(option[1:])*n/100)
            if scores["n"]!=n or sum(scores["requests"])!=expected:
                raise ValueError("inconsistent request budget")
        result[k]={"name":name,"rows":rows}
    return result


def checks(root,label):
    folder=root/f"proof-{label}"
    doc=read(folder/"manifest.json")
    if digest(folder/"gj-local-preview.otf")!=doc["font"] or doc["glyphs"]!=2709:
        raise ValueError("changed export")
    zoom=display_test(folder,doc)
    chrome=root/f"browser/{label}.json"
    count=None
    if chrome.exists():
        browser=read(chrome)
        if digest(folder/"gj-local-preview.woff2")!=browser["font"] or browser["sizes"]!=[24,48,128]:
            raise ValueError("incorrect browser comparison")
        count=browser["results"]["passed"]
    return {"name":label,"verified":zoom is not None and not zoom["failures"],
            "zoom":len(zoom["failures"]) if zoom is not None else None,
            "browser":count,"font":doc["font"],"inputs":doc["inputs"],"dense":dense(root,doc,label),
            "geometry":outline_checks(root,doc,label)}


def extras(root,labels):
    data={}
    for name in EXTRAS:
        row=[]
        sizes=None
        for key,mark in labels:
            path=root/f"peer-bridge/gj/extra/{key}-{name}.json"
            book=read(path)
            if book["sources"]["font"]!=mark or sizes is not None and book["sources"]["sizes"]!=sizes:
                raise ValueError("mixed size or font identities")
            sizes=book["sources"]["sizes"]
            row.append(book["passed"])
        data[name]={"sizes":sizes,"scores":row}
    return data


def examples(folder):
    import csv
    import numpy as np
    book=read(folder/"manifest.json")
    if any(digest(folder/p)!=book[k] for k,p in (("examples","examples.npz"),("mapping","mapping.csv"))):
        raise ValueError("wrong illustration tiles")
    with (folder/"mapping.csv").open(encoding="utf-8",newline="") as f:
        rows=list(csv.DictReader(f))
    cards=[]
    with np.load(folder/"examples.npz",allow_pickle=False) as data:
        for i,row in enumerate(rows):
            if not row["structure_match_all"]=="1" or "24" not in row["before_failed"].split():
                continue
            raw=data[f"{i}_24"]
            original,before,after=raw>=128
            difference=(after!=before).sum()
            if (difference==1 and (original!=after).sum()<(original!=before).sum()) or row["id"]=="GJ000594":
                cards.append({"id":row["id"],"ink":(raw>=128).astype(int).ravel().tolist(),
                              "cursive":bool(int(row["cursive_candidate"]))})
    cards.sort(key=lambda row:(row["id"]!="GJ000594",row["id"]))
    if not cards:
        raise ValueError("no representative samples")
    return cards[:8]


def collect(root):
    active=next(k for k in ("edge125","clean125","safe125","bridge125") if (root/f"proof-{k}/index.html").is_file())
    folder=root/f"proof-{active}"
    doc=read(folder/"manifest.json")
    audit=[checks(root,name) for name in ("peer1",active,"print13","solid13","detail13","optical13","print16","web16","refit16","webcut16","pulse16","tuned16") if (root/f"proof-{name}/index.html").exists()]
    ready=active!="bridge125" and (root/f"peer-bridge/gj/extra/{active}-common.json").exists()
    comparison=active if ready else "bridge125"
    key=active if ready else "q125"
    extra=extras(root,[("peer1",audit[0]["font"]),(key,checks(root,comparison)["font"])])
    combined=root/"combined-reading/draft.json"
    summary=read(combined)
    if (summary["evidence"]!=digest(root/"combined-reading/factor.json") or
        summary["source"]!=digest(root/"catalogue/complete/reading/proposals.json")):
        raise ValueError("composed edits missing parent checks")
    draft={k:summary[k] for k in ("before","after","counts")}
    models={}
    for name in ("forest-geometry-0","shape-paired-0","forest-paired-0","reranked-top","reranked","reranked-gated"):
        src=root/f"gesture/{name}/otf-peer.json"
        if src.exists():
            results=read(src)["results"]
            models[name]={s:result["all"] for s,result in results.items()}
    if doc["groups"]["all"]["after"]!=doc["stats"]["five"] or not (root/"board-reading/index.html").is_file():
        raise ValueError("missing or stale viewer")
    choices=cohorts(root)
    updated=extract(doc["stats"])
    if updated["requests"]!=choices["gj"]["rows"]["q125"]["requests"]:
        raise ValueError("inconsistent adaptive viewer")
    choices["gj"]["rows"]["q125"]=updated
    trials=measured(root)
    return {"groups":doc["groups"],"active":active,"extra":extra,"comparison":comparison,
            "optical":(root/"optical-review/index.html").is_file(),"measurements":trials,"panels":panels(root,trials),"virtuals":virtuals(root),"cases":examples(folder),"choices":choices,"audit":audit,"draft":draft,"models":models}


def build(root):
    data=collect(root)
    src=Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    raw=json.dumps(data,separators=(",",":"),ensure_ascii=False).replace("<",r"\u003c")
    if src.count("@@DATA@@")!=1:
        raise ValueError("missing report marker")
    html=src.replace("@@DATA@@",raw)
    path=root/"experiments.html"
    tmp=path.with_suffix(".tmp")
    tmp.write_text(html,encoding="utf-8")
    tmp.replace(path)
    from type_proof import build as type_comparison
    type_comparison(root)
    print(path,data["active"],len(data["cases"]),len(html),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    build(p.parse_args().root)
