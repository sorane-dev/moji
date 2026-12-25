"""Build full research-only fonts for paired review of group transfers."""
import argparse
from pathlib import Path
import tempfile
import os

from catalogue_quality import execute,differences
from band_guard import grades
from comparison import read
from metrics import save_json
from outline import compile_otf
from prepare import digest
from replay_specimen import programs
from style_review import STYLES
from terminal_data import source

FOLDER="bands"


def select_pilot(root):
    base=read(root/"catalogue/complete/reading/report.json")["rows"]
    data=read(root/FOLDER/"thinner/trial.json")
    keys=data["indices"]
    choices=[(base[i]["id"],options[0]["candidate"]) for i,options in zip(keys,data["rows"],strict=True)]
    after=execute(choices)["rows"]
    result=[]
    for i,row,options in zip(keys,after,data["rows"],strict=True):
        delta=differences(base[i],row)
        print("compare",i,[(k,v["safe"],round(v["iou"],5)) for k,v in delta.items()],flush=True)
        if (all(v["safe"] for v in delta.values()) and delta["legacy"]["iou"]>0
            and delta["mincho"]["iou"]>.005):
            result.append(dict(i=i,id=row["id"],original=base[i]["program"],**options[0]))
    return result


def verified(root,file):
    """Bind every displayed grade to the exact candidate, not just its glyph ID."""
    data=read(file)
    methods=data.get("source")
    if isinstance(methods,str):
        screen=file.parent/"screen.json"
        if digest(screen)!=methods:
            raise ValueError("changed grade assignment")
        methods=read(screen)["source"]
    if not methods:
        raise ValueError("missing registered review inputs")
    for group,expected in data.get("inputs",{}).items():
        if digest(root/FOLDER/group/"screen.json")!=expected:
            raise ValueError("changed screening evidence")
    origins={}
    for block,expected in methods.items():
        f=root/FOLDER/block
        if digest(f)!=expected:
            raise ValueError("different registration proposals")
        for r in read(f)["rows"]:
            if r["basic"] and r["visibly"] and not r["approved"]:
                key=(r["id"],r["candidate"],r["donor"])
                blocks=r.get("origins") or [block.split("/")[0]]
                for name in blocks:
                    if name not in origins.setdefault(key,[]):
                        origins[key].append(name)
    for row in data["rows"]:
        methods=origins.get((row["id"],row["candidate"],row["donor"]))
        if not methods or row["review"]!=grades(row):
            raise ValueError("not a reviewed local transfer")
        row["methods"]=methods
    return data["rows"]


def export(root, name, records):
    before=root/"catalogue/complete/reading"
    old=read(before/"report.json")["rows"]
    book=read(before/"proposals.json")
    rows,_,deps,_=source(root,"gj")
    if (book["audit"]!=digest(before/"report.json") or
        [x["id"] for x in old]!=[x["id"] for x in rows] or not records):
        raise ValueError("source mismatch or no glyphs")
    path=root/FOLDER/name
    path.mkdir(parents=True,exist_ok=True)
    work=[row["program"] for row in old]
    chosen=sorted(r["i"] for r in records)
    if len(set(chosen))!=len(chosen):
        raise ValueError("duplicate program")
    for v in records:
        i=v["i"]
        if (v["id"]!=rows[i]["id"] or rows[i]["cursive"] or v["original"]!=work[i]
            or v["candidate"]==work[i] or v.get("approved")):
            raise ValueError("uncontrolled entry")
        work[i]=v["candidate"]
    check=execute([(rows[i]["id"],work[i]) for i in chosen])["rows"]
    for row,i in zip(check,chosen,strict=True):
        v=next(k for k in records if k["i"]==i)
        v.update(before={f:old[i][f]["iou"] for f in ("mincho","legacy","gothic")},
                 after={f:row[f]["iou"] for f in ("mincho","legacy","gothic")},
                 variation=differences(old[i],row),approved=False)
    index={"base":digest(before/"proposals.json"),"glyphs":len(work),"rows":records,"fonts":{}}
    for weight,gothic in STYLES:
        label="gothic" if gothic else str(weight)
        previous=before/f"{label}-after.otf"
        current=path/f"{label}.otf"
        if digest(previous)!=book["fonts"][label]["after"]["sha256"]:
            raise ValueError("unverified old font")
        with tempfile.TemporaryDirectory(dir=path) as temp:
            file=Path(temp)/"draft.otf"
            compile_otf({"glyphs":work,"dependencies":deps,"weight":weight,"gothic":gothic},[],font_output=file)
            a=programs(previous,range(len(work)))
            b=programs(file,range(len(work)))
            diffs=[j for j,(x,y) in enumerate(zip(a,b,strict=True)) if x!=y]
            if (set(diffs)-set(chosen)) or (label=="400" and diffs!=chosen):
                raise ValueError("unexpected changes in complete CFF")
            os.replace(file,current)
        index["fonts"][label]={"sha":digest(current),"diffs":diffs}
        print("otf",label,len(diffs),flush=True)
    save_json(path/"export.json",index)
    print("export",name,len(chosen),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("name")
    p.add_argument("--records",type=Path)
    a=p.parse_args()
    export(a.root,a.name,verified(a.root,a.records) if a.records else select_pilot(a.root))
