"""Locate intrinsic regressions using raw, additive per-glyph measurements.

A one-glyph score saturates and is not an estimate of a whole-font grade.
The measurement API is used only for attribution. The full build always
recomputes the seven axes on the exact original 2,709-glyph cohort.
"""
import argparse
import gzip
import json
import os
import subprocess
from collections import Counter
from pathlib import Path

from catalogue_quality import baseline,config,identity
from comparison import read
from metrics import save_json
from prepare import ROOT,digest

EXE=ROOT/"target/release/examples/glyph_axis"
GROUP="catalogue/axes"
METRICS={
 "structure":("counter_leak_glyphs","t_junction_declared_glyphs","t_junction_proximity_glyphs","missing_ref_glyphs","oob_glyphs"),
 "legibility":("counters_128","counters_48","counters_24","counters_16"),
 "outline_hygiene":("acute_reversals_total","open_subpath_glyphs","non_finite_glyphs","tiny_segments_total"),
 "kage_craft":("p0_defect_glyphs","p1_defect_glyphs","curve_start_22_glyphs","tiny_kage_stroke_glyphs","depth_truncated_glyphs")}
STYLES=("mincho","gothic")


def specification():
    return {"catalogue":config(),"evaluator":digest(EXE),"fields":{k:list(v) for k,v in METRICS.items()}}


def measure(records):
    items,deps=identity()
    lines=[(key,int(items[key]["provisional_codepoint_hex"].removeprefix("U+"),16),program) for key,program in records]
    doc=json.loads(subprocess.check_output([EXE],input=json.dumps({"dependencies":deps,"glyphs":lines}).encode(),
        env={**os.environ,"RAYON_NUM_THREADS":"3"}))
    if len(doc)!=len(lines):
        raise ValueError("missing intrinsic metrics")
    return doc


def fields(row):
    return {style:{k:int(row[style][axis][k]) for axis,names in METRICS.items() for k in names}
        for style in STYLES}


def base(root,*,create=False):
    folder=root/GROUP
    path=folder/"baseline.gz"
    cfg=specification()
    if create and not path.exists():
        folder.mkdir(parents=True,exist_ok=True)
        doc=baseline(root)
        keys=[(r["id"],r["program"]) for r in doc["rows"]]
        summary={s:{a["id"]:a["metrics"] for a in doc["intrinsic"][s]["axes"]} for s in STYLES}
        result={}
        for j in range(0,len(keys),384):
            current=keys[j:j+384]
            batch=measure(current)
            for (name,_),row in zip(current,batch,strict=True):
                result[name]=fields(row)
            print("axes",len(result),flush=True)
        expected=fields(summary)
        for s,g in expected.items():
            for k,n in g.items():
                total=sum(v[s][k] for v in result.values())
                if n!=total:
                    raise ValueError(f"{s} {k}: {n} != {total}")
        with gzip.open(path,"wt",compresslevel=4) as f:
            json.dump(result,f)
        save_json(path.with_suffix(".json"),{"config":cfg,"file":digest(path),"verified":expected})
    if read(path.with_suffix(".json"))["config"]!=cfg or read(path.with_suffix(".json"))["file"]!=digest(path):
        raise ValueError("changed intrinsic sources")
    with gzip.open(path,"rt") as f:
        return json.load(f)


def attribution(root,items):
    references=base(root)
    rows=[]
    for j in range(0,len(items),256):
        batch=items[j:j+256]
        records=measure([(r["id"],r["candidate"]) for r in batch])
        for case,record in zip(batch,records,strict=True):
            name=case["id"]
            source=references[name]
            actual=fields(record)
            d={s:{k:v-source[s][k] for k,v in actual[s].items() if v!=source[s][k]} for s in STYLES}
            rows.append({"id":name,"candidate":case["candidate"],"delta":d})
    return rows


def audit(root,key):
    source=root/"catalogue/complete"/key/"proposals.json"
    cases=read(source)["items"]
    result=attribution(root,cases)
    for style in STYLES:
        changes=Counter()
        for case in result:
            for name,difference in case["delta"][style].items():
                changes[(name,"increase" if difference>0 else "decrease")]+=abs(difference)
        print(key,style,dict(changes),flush=True)
    save_json(root/GROUP/f"{key}.json",{"source":digest(source),"config":specification(),"rows":result})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("stages",nargs="+",choices=("baseline","extended","counters","ranked","repairs"))
    a=p.parse_args()
    for k in a.stages:
        if k=="baseline":
            base(a.root,create=True)
        else:
            audit(a.root,k)
