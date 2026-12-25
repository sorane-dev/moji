"""Verify entry corrections jointly with the previously screened full font."""
import argparse
from pathlib import Path

from axis_detail import specification
from axis_screen import choose,protect
from catalogue_build import publish_local,repair
from catalogue_pool import decide
from comparison import read
from entry_data import KEY
from factor_review import run as factor
from prepare import digest


def select(previous,starts):
    used={v["id"] for v in previous}
    if len(used)!=len(previous) or any(v["approved"] or not protect(v["local_intrinsic"],True)
        or decide(v)!=v["gates"] or not (v["gates"]["retained"] or repair(v)) for v in previous):
        raise ValueError("unexpected previous review")
    pool=[]
    for item in starts:
        if item["kind"]!="entry" or item["approved"] or decide(item)!=item["gates"]:
            raise ValueError("unverified stroke start")
        ok=(item["gates"]["retained"] or repair(item)) and protect(item["axes"],True)
        if item["reading"]!=ok:
            raise ValueError("start review drift")
        if ok and item["id"] not in used:
            pool.append(dict(item,local_intrinsic=item["axes"]))
    return previous+choose(pool)


def run(root,section,label):
    base=root/"catalogue/complete/reading"
    trace=base/"proposals.json"
    parent=read(trace)
    folder=root/KEY/section
    file=folder/"reviewed.json"
    check=read(file)
    if (parent["audit"]!=digest(base/"report.json") or check["inputs"]!=digest(folder/"proposals.json")
        or check["axes"]!=specification()):
        raise ValueError("changed input review")
    items=select(parent["items"],check["items"])
    out=base.parent/label
    extra=len(items)-len(parent["items"])
    print("retaining existing corrections",len(parent["items"]),"added",extra,flush=True)
    sources={"reading":digest(trace),section:digest(file)}
    if (out/"proposals.json").exists():
        if read(out/"proposals.json")["sources"]!=sources:
            raise ValueError("different previous proof")
    else:
        publish_local(root,out,items,trace,sources,extended=True,
            heading="文選の始筆を含む修正案",note=f" 前回の変更に始筆の修正{extra}字を加えました。")
    factor(root,label)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--section",default="all-starts")
    p.add_argument("--label",default="reading-starts")
    a=p.parse_args()
    run(a.root,a.section,a.label)
