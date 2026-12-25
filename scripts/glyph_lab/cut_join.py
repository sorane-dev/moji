"""Assemble both sides of a glyph from one image. The query program is hidden.

Consider two complementary regions returned by the trained image locator.
Only training donors and pixels are available to the compiler. An unpaired
prediction is counted as an abstention. Apply any quality filters afterwards.
"""
import argparse
from collections import defaultdict
from pathlib import Path
from time import monotonic

from band_dictionary import Dictionary, GROUP
from band_fit import transform
from band_refine import BINARY, STEPS, optimize
from comparison import read
from cut_match import rank, PARTS
from highres import images
from metrics import save_json
from prepare import digest

BLOCK=16


def align(net,key,span):
    r=net.entries[key]
    ratio=span/r["span"]
    if not .58<ratio<1.62:
        return
    scales=[1.,1.]
    offsets=[0.,0.]
    scales[r["axis"]]=ratio
    if r["flip"]:
        offsets[r["axis"]]=200.*(1.-ratio)
    pens=net.prog[r["master"]].split("$")
    group=[transform(pens[j],scales,offsets) for j in r["idx"]]
    for p in group:
        if any(not -14.5<float(v)<214.5 for v in p.split(":")[3:]):
            return
    return group


def propose(net,rows,method="counted",limit=2):
    """Both sides cast a vote for the same cut. Keep the parts intact."""
    candidates={}
    for a in rows:
        q=a["query"]
        if q["flip"]!=0:
            continue
        for b in rows:
            r=b["query"]
            if r["flip"]!=1 or q["axis"]!=r["axis"] or abs(a["offset"]-b["offset"])>2:
                continue
            span=round((q["span"]+200.-r["span"])*.5,4)
            def best(v,size):
                for score,g in rank(v,net,method)[:3]:
                    ps=align(net,g,size)
                    if ps:
                        yield score,g,ps
            for x,i,first in best(a,span):
                for y,j,last in best(b,200.-span):
                    score=.65*min(x,y)+.35*max(x,y)-.02*abs(a["offset"]-b["offset"])
                    line="$".join(first+last)
                    value={"score":score,"axis":q["axis"],"position":span,"donors":[i,j],
                        "sizes":[len(first),len(last)],"candidate":line}
                    if line not in candidates or score>candidates[line]["score"]:
                        candidates[line]=value
    return sorted(candidates.values(),key=lambda t:-t["score"])[:limit]


def run(root,folder,part,method,*,limit=2,threads=2,view="ref",threshold=None):
    if method=="projection" and part=="gj":
        raise ValueError("projection is a known-letter baseline")
    start=monotonic()
    net=Dictionary(root)
    source=folder/f"search-{part}-{view}.json"
    doc=read(source)
    cfg=doc["config"]
    if (cfg["donors"]!=digest(root/GROUP/"dictionary.json")
        or cfg["images"]!=digest(root/part/"manifest.json")):
        raise ValueError("changed images or labels")
    raw=images(root/part,view,128)
    nested=defaultdict(list)
    for row in doc["projection" if method=="projection" else "rows"]:
        nested[row["i"]].append(row)
    if sorted(nested)!=list(range(len(raw))):
        raise ValueError("missing test images")
    records=[]
    for i in range(len(raw)):
        options=propose(net,nested[i],method,limit)
        if threshold is not None and options and options[0]["score"]<threshold:
            options=[]
        if options:
            records.append({"i":i,"options":options})
    directory=folder/f"join-{part}-{view}-{method}"
    directory.mkdir(exist_ok=True)
    config={"search":digest(source),"policy":method,"max":limit,"threshold":threshold,
        "positions":[row["i"] for row in records],"steps":list(STEPS),"solver":digest(BINARY)}
    print("paired",method,len(records),len(raw),flush=True)
    finished=[]
    for j in range(0,len(records),BLOCK):
        dest=directory/f"proposals-{j:05}.json"
        chunk=records[j:j+BLOCK]
        ids=[r["i"] for r in chunk]
        if dest.exists():
            previous=read(dest)
            if previous["config"]!=config or [r["i"] for r in previous["rows"]]!=ids:
                raise ValueError("altered component plan")
            finished.extend(previous["rows"])
            continue
        tasks=[]
        work=[]
        for case in chunk:
            for v in case["options"]:
                tasks.append({"target":case["i"],"program":v["candidate"],"start":0,
                              "end":sum(v["sizes"])})
                work.append(v)
        optimize(ids,tasks,work,raw,{},threads=threads)
        for case in chunk:
            case["selected"]=max(range(len(case["options"])),key=lambda k:case["options"][k]["register"]["after"])
        save_json(dest,dict(rows=chunk,config=config))
        finished.extend(chunk)
        if j%(BLOCK*4)==0 or len(finished)==len(records):
            print("joined",len(finished),round(monotonic()-start,1),flush=True)
    save_json(directory/"proposals.json",dict(rows=finished,config=config,population=len(raw)))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("part",choices=PARTS)
    p.add_argument("method",choices=("counted","projection","encoded"))
    p.add_argument("--view",choices=("ref","src","dst"),default="ref")
    p.add_argument("--limit",type=int,default=2)
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--threshold",type=float)
    a=p.parse_args()
    run(a.root,a.folder,a.part,a.method,limit=a.limit,threads=a.threads,threshold=a.threshold,view=a.view)
