"""Apply the publication and independent font tests to a new KAGE estimator.

Cache unsuccessful candidates too, including the exact gate that rejected
each one. No tentative replacement is applied to the production dictionary.
"""
import gzip
import json
from collections import Counter
from time import monotonic

from catalogue_pool import SCALES,VIEW,assess_family
from catalogue_quality import baseline,config
from comparison import read
from metrics import save_json
from prepare import digest
from terminal_data import source
from weight_controls import BLOCK,checkpoint
from weight_panel import classify,evaluate
from weight_trials import passing

CHUNK=704


def specification(spec):
    return {"input":spec,"evaluator":config(),"batch":BLOCK,"sizes":list(SCALES),"view":list(VIEW)}


def first(root,folder,spec,proposals):
    start=monotonic()
    reference=baseline(root)
    rows,programs,deps,font=source(root,"gj")
    key=specification(spec)
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/"primary.gz"
    if path.with_suffix(".json").exists():
        return restore(root,folder,spec)
    seen=set()
    stats=Counter()
    eligible=[]
    print(folder.name,"input",len(proposals),flush=True)
    for i in range(0,len(proposals),CHUNK):
        chunk=proposals[i:i+CHUNK]
        for t in chunk:
            index=t["master"]
            token=(t["id"],t["candidate"])
            if (t["approved"] or t["cursive"] or rows[index]["cursive"] or t["id"]!=rows[index]["id"]
                    or programs[index]!=t["original"] or t["original"]==t["candidate"] or token in seen):
                raise ValueError("duplicate, unchanged or incorrect candidate")
            seen.add(token)
        assess_family(chunk,reference,deps)
        for t in chunk:
            change=t["variation"]
            safe=all(k["safe"] for k in change.values())
            t["family"]=passing({"change":change})
            stats.update({"safe":int(safe),"primary":int(t["family"])})
            if t["family"]:
                eligible.append(t)
        if not i%(CHUNK*5) or i+len(chunk)==len(proposals):
            print("primary",i+len(chunk),dict(stats),round(monotonic()-start,1),flush=True)
    for j in range(0,len(eligible),BLOCK):
        chunk=eligible[j:j+BLOCK]
        evaluate(chunk,rows,programs,deps,font,custom=True)
        for t in chunk:
            tests=classify(t)
            t.update(stable=tests["invariant"],eligible=tests["eligible"])
            if t["eligible"]:
                stats.update({"eligible":1,"qualified":int(t["qualified"]),"stable":int(t["stable"])})
    with gzip.open(path,"wt",compresslevel=2) as f:
        json.dump(proposals,f,allow_nan=False)
    save_json(path.with_suffix(".json"),{"config":key,"data":digest(path),"n":len(proposals),"outcomes":dict(stats)})
    print("primary",dict(stats),flush=True)
    return [r for r in eligible if r["eligible"]]


def restore(root,folder,spec):
    path=folder/"primary.gz"
    doc=read(path.with_suffix(".json"))
    if doc["config"]!=specification(spec) or doc["data"]!=digest(path):
        raise ValueError("changed primary evaluation")
    with gzip.open(path,"rt") as f:
        records=json.load(f)
    if len(records)!=doc["n"]:
        raise ValueError("record count mismatch")
    return [r for r in records if r.get("eligible")]


def check(root,home,spec,*,create=False):
    start=monotonic()
    items=restore(root,home,spec)
    folder=home/"controls"
    if create:
        folder.mkdir(exist_ok=True)
    context={"primary":digest(home/"primary.json"),"settings":specification(spec)}
    rows=[]
    totals=Counter()
    for i in range(0,len(items),BLOCK):
        result=checkpoint(root,folder,context,i,items[i:i+BLOCK],create)
        for r in result:
            totals.update(k for k,v in {**r["gates"],**r["evidence"]}.items() if v)
        rows.extend(result)
        if create:
            print("controls",len(rows),len(items),dict(totals),round(monotonic()-start,1),flush=True)
    stats={"config":context,"n":len(rows),"outcomes":dict(totals),
           "supported_ids":sorted(set(r["id"] for r in rows if r["evidence"]["supported"]))}
    stamp=folder/"audit.json"
    if create:
        save_json(stamp,stats)
    if read(stamp)!=stats:
        raise ValueError("independent tests changed")
    return rows
