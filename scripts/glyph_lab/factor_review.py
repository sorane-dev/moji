"""Verify a composed local draft without rewriting the release catalogue."""
import argparse
from pathlib import Path
from comparison import read
from catalogue_quality import baseline,aggregate
from factor import learn,confirm
from prepare import digest
from metrics import save_json


def compose(old,reviewed,adjustments,aliases):
    if not old or list(old)!=list(reviewed):
        raise ValueError("different character sets or order")
    drafts={}
    live=dict(old)
    for stage,batch in (("reading",adjustments),("components",aliases)):
        names=set()
        for item in batch:
            key=item["id"]
            if key in names or live.get(key)!=item["original"] or item["approved"] is not False:
                raise ValueError("unverified change in "+stage)
            names.add(key)
            proposal=drafts.setdefault(key,{"id":key,"original":old[key],"steps":[],"approved":False})
            proposal["steps"].append(stage)
            live[key]=proposal["candidate"]=item["candidate"]
        if stage=="reading" and live!=reviewed:
            raise ValueError("intermediate draft disagreement")
    return live,[drafts[k] for k in old if k in drafts]


def programs(doc):
    rows={r["id"]:r["program"] for r in doc["rows"]}
    if len(rows)!=len(doc["rows"]):
        raise ValueError("duplicate ids")
    return rows


def run(root,label):
    folder=root/"catalogue/complete"/label
    source=folder/"proposals.json"
    prior=baseline(root)
    review=read(folder/"report.json")
    plan=read(source)
    if digest(folder/"report.json")!=plan["audit"] or digest(folder/"summary.json")!=plan["summary"]:
        raise ValueError("review digest mismatch")
    original=programs(prior)
    new=programs(review)
    defs,changes=learn(list(new.items()))
    combined,items=compose(original,new,plan["items"],changes)
    directory=root/("combined-"+label)
    directory.mkdir()
    confirm(root,review,directory,defs,changes)
    if programs(read(directory/"report.json"))!=combined:
        raise ValueError("the combined document changed")
    data=read(directory/"factor.json")
    if data["before"]!=read(folder/"summary.json")["after"]:
        raise ValueError("missing intermediate stage")
    for name,value in data["fonts"].items():
        if digest(folder/f"{name}-after.otf")!=value:
            raise ValueError("reviewed OTF differs after composing "+name)
    total={"adjustments":len(plan["items"]),"factored":len(changes),
        "overlap":sum(len(r["steps"])==2 for r in items),"changed":len(items)}
    save_json(directory/"draft.json",{"base":"GJ-2026-12-21.2","source":digest(source),
        "evidence":digest(directory/"factor.json"),"fonts":data["fonts"],
        "counts":total,"dependencies":defs,"items":items,"before":aggregate(prior),
        "after":data["after"]})
    print("composed",total,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--label",default="reading")
    a=p.parse_args()
    run(a.root,a.label)
