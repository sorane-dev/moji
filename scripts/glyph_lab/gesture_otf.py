"""A round trip to KAGE, four fonts and the original held-out strokes.

Give the method a neutral chord with the original endpoints, a context,
and a guide from a different font. Use true KAGE compilations *only* to
score the proposed reconstruction afterwards. An intact line is also a
control for false modifications. Every trial changes a single pen.
"""
import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from catalogue_pool import style_id
from gesture_data import GROUP,read_data
from gesture_net import family
from gesture_shape import estimates,replace,substitute,variants
from metrics import save_json
from prepare import digest
from quality import SIZES,metrics
from style_review import STYLES,family as render
from terminal_data import source

BLOCK=96


def predictions(root,part,method,*,prior_only=False):
    _,m,v,names=read_data(root,part)
    z,mask,accepted=estimates(root,method,(m,v,names),part,prior_only=prior_only)
    rows,lines,deps,_=source(root,part)
    if [r["id"] for r in rows]!=names:
        raise ValueError("misaligned challenge")
    groups=family(m)
    records=[]
    for j in np.flatnonzero(mask):
        i,k=map(int,m[j,:2])
        p=lines[i].split("$")[k]
        positive=bool(m[j,7])
        visible=replace(p,0,.5,0.) if positive else p
        chosen=None
        if accepted[j]:
            chosen=next(variants(visible,z[j]),None)
        pred=chosen[0] if chosen else visible
        records.append({"id":names[i],"i":i,"pen":k,"original":p,"flat":visible,"predicted":pred,
            "positive":positive,"group":"sloped" if groups[j] else "short","modified":visible!=pred})
    return lines,deps,records


def benchmark(lines,deps,records,style):
    # Only negatives on which a change was actually proposed need compiling.
    cases=[r for r in records if r["positive"] or r["modified"]]
    for start in range(0,len(cases),BLOCK):
        batch=cases[start:start+BLOCK]
        paths=[]
        for r in batch:
            program=lines[r["i"]]
            paths.extend([program,substitute(program,r["pen"],r["flat"]),substitute(program,r["pen"],r["predicted"])])
        planes,_,outside=render(paths,deps,style)
        for i,r in enumerate(batch):
            ref,base,pred=3*i,3*i+1,3*i+2
            def trial(k,ref=ref):
                per=[metrics(planes[s][ref],planes[s][k]) for s in SIZES]
                leak=any(k+1 in outside[s] for s in SIZES)
                return {"pass":not leak and not any(t["changed"] for t in per),
                        "lost":any(t["lost"] for t in per),"iou":[t["iou"] for t in per],
                        "clipped":leak}
            r.setdefault("proof",{})[style_id(style)]={"original_clipped":any(ref+1 in outside[s] for s in SIZES),
                "before":trial(base),"after":trial(pred)}


def report(cases,label):
    selected=[r for r in cases if r["positive"]]
    controls=[r for r in cases if not r["positive"]]
    proof=[r["proof"][label] for r in selected]
    eligible=[r for r in proof if not r["original_clipped"]]
    failures=[r["proof"][label]["after"] for r in controls if r["modified"] and not r["proof"][label]["original_clipped"]]
    result={"positive":len(selected),"controls":len(controls),"changed_controls":len(failures),
        "damaged_controls":sum(not t["pass"] for t in failures),"lost_controls":sum(t["lost"] for t in failures),
        "eligible":len(eligible),"reference_clipped":len(proof)-len(eligible),
        "modified":sum(r["modified"] for r in selected)}
    for k in ("before","after"):
        result[k]={"pass":sum(r[k]["pass"] for r in eligible),"clipped":sum(r[k]["clipped"] for r in eligible),
            "lost":sum(r[k]["lost"] for r in eligible),
            "iou":np.mean([r[k]["iou"] for r in eligible],axis=0).tolist() if eligible else []}
    result["recovered"]=sum(r["after"]["pass"] and not r["before"]["pass"] for r in eligible)
    result["regressed"]=sum(not r["after"]["pass"] and r["before"]["pass"] for r in eligible)
    return result


def evaluate(dest,part,method,source_digest,lines,deps,cases):
    start=monotonic()
    print(method,part,len(cases),Counter((r["positive"],r["modified"]) for r in cases),flush=True)
    results={}
    for style in STYLES:
        key=style_id(style)
        benchmark(lines,deps,cases,style)
        stats=results[key]={
            g:report([r for r in cases if g=="all" or r["group"]==g],key)
            for g in ("all","short","sloped")}
        t=stats["all"]
        print(method,part,key,t["eligible"],t["before"]["pass"],t["after"]["pass"],
              "restored",t["recovered"],"regressed",t["regressed"],"controls",t["damaged_controls"],
              "delta128",round(t["after"]["iou"][2]-t["before"]["iou"][2],6),
              round(monotonic()-start,1),flush=True)
    save_json(dest,{"source":source_digest,"part":part,
        "sizes":list(SIZES),"n":len(cases),"results":results,"records":cases})

def run(root,part,method,*,prior_only=False):
    directory=root/GROUP/method
    dest=directory/(f"otf-prior-{part}.json" if prior_only else f"otf-{part}.json")
    lines,deps,cases=predictions(root,part,method,prior_only=prior_only)
    evaluate(dest,part,method,digest(directory/"metrics.json"),lines,deps,cases)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("model")
    p.add_argument("part",choices=("peer","test","confirm","reserve512"))
    p.add_argument("--prior",action="store_true")
    args=p.parse_args()
    run(args.root,args.part,args.model,prior_only=args.prior)
