"""Re-test recovered strokes in the joint, factored GJ catalogue experiment."""
import argparse
from collections import Counter
from pathlib import Path
import numpy as np

from axis_screen import protect
from band_guard import grades
from band_review import GROUP,score
from catalogue_build import publish_local,repair
from catalogue_pool import decide,style_id
from comparison import read
from factor_review import run as factor
from fidelity import Master
from metrics import save_json
from prepare import digest
from quality import SIZES
from scale_data import teach
from style_review import STYLES,audit
from terminal_data import source
from terminal_review import hold


def qualified(check):
    # Require nondecreasing binary and continuous overlap at all four primary sizes.
    return bool(check["grammar"] and check["pixels"] and not check["loss"] and
        all(s["missing"]<=0 and (s["before"] or not s["after"])
            for s in check["faces"]["400"]["sizes"].values()))


def review(root,folder):
    base=root/"catalogue/complete/reading"
    d=read(folder/"export.json")
    draft=read(base/"proposals.json")
    rows,original,deps,ref=source(root,"gj")
    if digest(base/"proposals.json")!=d["base"] or digest(base/"report.json")!=draft["audit"]:
        raise ValueError("different source")
    initial=read(base/"report.json")["rows"]
    records=d["rows"]
    ids=np.array([v["i"] for v in records])
    if len(set(ids))!=len(records) or not records:
        raise ValueError("ambiguous controls")
    for v in records:
        j=v["i"]
        if (rows[j]["id"]!=v["id"] or rows[j]["cursive"] or v["approved"]
            or v["original"]!=initial[j]["program"] or grades(v)!=v["review"] or not v["review"]["strict"]):
            raise ValueError("not a reviewed transfer")
    teacher=Master(ref,[rows[j] for j in ids])
    checks=audit([(original[v["i"]],v["candidate"]) for v in records],deps,
                 {s:teach(teacher,s) for s in SIZES})
    items=[]
    for v,t in zip(records,checks,strict=True):
        i=v["i"]
        items.append(dict(id=v["id"],master=i,original=original[i],candidate=v["candidate"],
            prior=[original[i]],new=v["candidate"],kind="group",cursive=False,
            approved=False,local_intrinsic=v["axes"],identity=v["identity"],
            independent=v["independent"],variation=v["published"],score=score(v),
            qualified=qualified(t),faces=t["faces"],stable=t["stable"],donor=v["donor"]))
    for style in STYLES:
        key=style_id(style)
        a=base/f"{key}-before.otf"
        b=folder/f"{key}.otf"
        if digest(a)!=draft["fonts"][key]["before"]["sha256"] or digest(b)!=d["fonts"][key]["sha"]:
            raise ValueError("different outline")
        hold(a,b,teacher,ids,key,items)
    for v in items:
        v["gates"]=decide(v)
    print("recovered",len(items),"qualified",sum(v["qualified"] for v in items),
          Counter(k for v in items for k,ok in v["gates"].items() if ok),
          "repair",sum(repair(v) for v in items),flush=True)
    return items


def acceptable(v):
    return not v["approved"] and v["gates"]==decide(v) and protect(v["local_intrinsic"],True) and (
        v["gates"]["retained"] or repair(v))


def run(root,section,label):
    base=root/"catalogue/complete/reading-starts"
    path=base/"proposals.json"
    plan=read(path)
    if digest(base/"report.json")!=plan["audit"] or not all(map(acceptable,plan["items"])):
        raise ValueError("unverified inputs")
    old={v["id"]:v for v in plan["items"]}
    folder=root/GROUP/section
    records=review(root,folder)
    sources={"reading-starts":digest(path),section:digest(folder/"export.json")}
    save_json(folder/"combined.json",dict(inputs=sources,items=records))
    pool={v["id"]:v for v in records if acceptable(v)}
    # Keep earlier edits that weren't present in the registered starting design.
    prior={q["id"]:q["candidate"] for q in read(base.parent/"reading/proposals.json")["items"]}
    for name in set(pool)&set(old):
        if prior.get(name)!=old[name]["candidate"]:
            del pool[name]
    print("additional",len(pool.keys()-old.keys()),"replaced",len(pool.keys()&old.keys()),flush=True)
    if not pool:
        raise ValueError("no compatible changes")
    combined=old|pool
    out=base.parent/label
    if (out/"proposals.json").exists():
        if read(out/"proposals.json")["sources"]!=sources:
            raise ValueError("different combined draft")
    else:
        publish_local(root,out,list(combined.values()),path,sources,extended=True,
            heading="文選の筆画を組み直した修正案",note=f" MJの筆画を利用した修正{len(pool)}字を含みます。")
    factor(root,label)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("label")
    a=p.parse_args()
    run(a.root,a.section,a.label)
