"""Close the image-to-component loop without reading query KAGE or font outlines.

Detection, lookup and rank only use raster inputs. The last pass measures
recovered strokes against the hidden known MJ geometry, once per target.
"""
import argparse
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from band_dictionary import Dictionary, GROUP, splits
from band_model import Model, geometry, similarity
from comparison import read
from cut_study import CENTERS, PARTS, RADIUS, checkpoint, proposals, raster, run
from highres import images
from metrics import save_json
from prepare import digest
from terminal_data import source

DEPTH=10
LOOKUP=6
METHODS=("projection","located","encoded","counted")


def observations(root,name,epoch,part,view):
    folder=root/GROUP/"cuts"/name/f"epoch-{epoch:03}"
    path=folder/f"{part}-{view}.npz"
    info=path.with_suffix(".json")
    if not info.exists():
        run(root,name,epoch,part,view)
    _,cfg=checkpoint(root,name,epoch)
    src=root/part
    cfg.update(image=digest(src/f"{view}128.raw"),order=digest(src/"manifest.json"))
    log=read(info)
    if log["config"]!=cfg or log["outputs"]!=digest(path):
        raise ValueError("stale image locations")
    raw=images(src,view,128)
    with np.load(path,allow_pickle=False) as z:
        score,count=z["score"],z["count"]
    if not (len(score)==len(count)==len(raw)):
        raise ValueError("missing response")
    return raw,score,count,digest(info)


def regions(pred,counts,limit=DEPTH):
    records=[]
    for i,score in enumerate(pred):
        for v,a,j,b in proposals(score,limit):
            span=200.-CENTERS[j] if b else CENTERS[j]
            q=dict(axis=a,span=float(span),flip=b)
            item=dict(i=i,query=q,offset=j,likely=v)
            if counts is not None:
                item["counts"]=counts[i,a,j,b].tolist()
            records.append(item)
    return records


def lookup(net,model,raw,cases,*,encoded=True):
    hits=model.lookup(net,[(raw[r["i"]],r["query"]) for r in cases],
        ("raw","combined") if encoded else ("raw",))
    for method,results in hits.items():
        for r,p in zip(cases,results,strict=True):
            r[method]=p


def rank(row,net,key):
    encoder=key in ("encoded","counted")
    groups=row["combined" if encoder else "raw"][:LOOKUP]
    result=[]
    for g,v,raw in groups:
        n=len(net.entries[g]["idx"])
        via_image=.65*v+.35*raw if encoder else v
        expected=row["counts"][n-2] if key=="counted" else 0.
        weight=via_image+.21*row["likely"]+.052*expected
        result.append((weight,int(g)))
    return sorted(result,reverse=True)


def grade(net,rows,programs,labels,key):
    @lru_cache(maxsize=None)
    def hidden(index):
        r=net.entries[index]
        return geometry(net.prog[r["master"]],r)
    combined=defaultdict(list)
    for item in rows:
        candidates=rank(item,net,key)
        if candidates:
            combined[item["i"]].append((candidates[0][0],item["query"],candidates))
    totals=np.zeros((4,3),int)
    hit=np.zeros((4,3),int)
    attempted=eligible=n=0
    for i,(program,truth) in enumerate(zip(programs,labels,strict=True)):
        if truth:
            eligible+=1
        n+=len(truth)
        candidates=sorted(combined[i],key=lambda q:-q[0])
        attempted+=bool(candidates)
        expected=[geometry(program,r) for r in truth]
        for d,depth in enumerate((1,3,6,DEPTH)):
            for z,k in enumerate((1,3,LOOKUP)):
                used=set()
                for _,q,groups in candidates[:depth]:
                    valid=[(abs(q["span"]-t["span"]),j) for j,t in enumerate(truth)
                           if (j not in used and q["axis"]==t["axis"] and q["flip"]==t["flip"]
                             and abs(q["span"]-t["span"])<=RADIUS)]
                    for _,j in sorted(valid):
                        if any(similarity(expected[j],hidden(pos)) for _,pos in groups[:k]):
                            used.add(j)
                            break
                totals[d,z]+=len(used)
                hit[d,z]+=bool(used)
    return {"queries":len(programs),"eligible":eligible,"n":n,"attempted":attempted,
            "groups":totals.tolist(),"glyphs":hit.tolist()}


def run_search(root,name,epoch,section,pair,part,view="ref"):
    net=Dictionary(root)
    model=Model(root,section,pair)
    raw,pred,counts,token=observations(root,name,epoch,part,view)
    folder=root/GROUP/"cuts"/name/f"epoch-{epoch:03}"/f"{section}-{pair:03}"
    folder.mkdir(exist_ok=True)
    file=folder/f"search-{part}-{view}.json"
    cfg={"count":len(raw),"observations":token,"model":model.config,"depth":DEPTH,"top":LOOKUP,
         "images":digest(root/part/"manifest.json"),"donors":digest(root/GROUP/"dictionary.json")}
    if not file.is_file():
        rows=regions(pred,counts)
        lookup(net,model,raw,rows)
        base=[]
        if part!="gj":
            space=1.-raster(raw).mean(3)/255.
            base=regions(np.repeat(space[:,:,:,None],2,3),None)
            # Same queries and orientation, no detector scores or count predictions.
            simple=net.search([(raw[t["i"]],t["query"]) for t in base],count=12)
            for r,v in zip(base,simple,strict=True):
                r["raw"]=[(g,s-.095*abs(np.log(net.entries[g]["span"]/r["query"]["span"])),s) for g,s in v]
        save_json(file,dict(config=cfg,rows=rows,projection=base))
    incoming=read(file)
    if incoming["config"]!=cfg:
        raise ValueError("changed query")
    if part=="gj":
        print("proposed",len(raw),len(incoming["rows"]),flush=True)
        return
    # Evaluation starts here. Re-read candidates from disk, then load hidden strokes.
    records,programs,deps,_=source(root,part)
    known={t["id"] for t in net.ids}
    if len(records)!=len(raw) or any(r["id"] in known for r in records):
        raise ValueError("regrouped data")
    labels=[list(splits(p,deps)) for p in programs]
    results={}
    for key in METHODS:
        x=grade(net,incoming["projection" if key=="projection" else "rows"],programs,labels,key)
        results[key]=x
        print(name,epoch,section,pair,part,view,key,x["eligible"],x["n"],
            [x["glyphs"][0][0],x["glyphs"][1][0],x["glyphs"][1][1],x["glyphs"][-1][-1]],
            [x["groups"][-1][0],x["groups"][-1][-1]],flush=True)
    save_json(folder/f"results-{part}-{view}.json",dict(input=digest(file),metrics=results))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("name")
    p.add_argument("epoch",type=int)
    p.add_argument("section")
    p.add_argument("pair",type=int)
    p.add_argument("part",choices=PARTS)
    p.add_argument("--view",choices=("ref","src","dst"),default="ref")
    a=p.parse_args()
    run_search(a.root,a.name,a.epoch,a.section,a.pair,a.part,a.view)
