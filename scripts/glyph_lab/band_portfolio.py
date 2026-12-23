"""Combine independently rendered trials. Keep the full program from one trial.

One id may have many proposals (including several with the same donor).
A larger gain on a common view cannot outrank passing the full review.
"""
import argparse
from collections import Counter
from pathlib import Path

from band_export import verified
from band_review import GROUP,score
from comparison import read
from metrics import save_json
from prepare import digest


def rank(row):
    r=row["review"]
    return (r["strict"],r["sample"],r["standard"],r["clean"],
            not r["lost"],not r["gaps"],r["axis"],score(row),
            -r["unsupported"],row["candidate"])


def select(rows):
    winners={}
    for r in rows:
        if r.get("approved") or not r["basic"] or not r["visibly"]:
            raise ValueError("unreviewed proposal")
        if not r["review"]["identity"]:
            continue
        i=r["id"]
        if i not in winners or rank(winners[i])<rank(r):
            winners[i]=r
    return sorted(winners.values(),key=rank,reverse=True)


def assemble(root,folder,groups):
    inputs={}
    sources={}
    rows=[]
    for group in groups:
        file=root/GROUP/group/"screen.json"
        inputs[group]=digest(file)
        for name,checksum in read(file)["source"].items():
            if sources.setdefault(name,checksum)!=checksum:
                raise ValueError("conflicting source record")
        rows.extend(verified(root,file))
    chosen=select(rows)
    stages=["identity","standard","sample","strict"]
    out=root/GROUP/folder
    out.mkdir(exist_ok=True)
    for stage in stages:
        keep=[x for x in chosen if x["review"][stage]]
        if stage=="identity":
            stage="screen"
        methods=Counter(x.get("transform","full") for x in keep)
        stats={k:sum(x["review"][k] for x in keep) for k in stages}
        gain=sum(x["variation"]["mincho"]["iou"] for x in keep)/max(len(keep),1)
        print(stage,len(keep),stats,"mincho",round(gain,6),dict(methods),flush=True)
        save_json(out/(stage+".json"),dict(source=sources,inputs=inputs,
                    counts=stats,observations=len(rows),rows=keep))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("folder")
    p.add_argument("groups",nargs="+")
    a=p.parse_args()
    assemble(a.root,a.folder,a.groups)
