"""Recheck start proposals against all four faces and both rendering engines."""
import argparse
from collections import Counter
from pathlib import Path
import tempfile

from axis_detail import attribution,specification
from axis_screen import protect
from catalogue_build import repair
from catalogue_pool import assess_family,decide,inspect
from catalogue_quality import baseline
from comparison import read
from entry_data import KEY
from metrics import save_json
from prepare import digest


def run(root,label):
    directory=root/KEY/label
    file=directory/"proposals.json"
    if not file.exists():
        if read(directory/"screen.json")["accepted"]:
            raise ValueError("missing proposed edits")
        print(label,"no candidates")
        return
    doc=read(file)
    if doc["inputs"]!=digest(directory/"safeguards.json"):
        raise ValueError("different input proposals")
    items=doc["items"]
    for v in items:
        if v["approved"] or v["operator"]!="entry":
            raise ValueError("expected start hypotheses")
        v["qualified"]=v["strong"] and not v["cursive"] and v["group"] in ("stable","changes")
        v["kind"]="entry"
    assess_family(items,baseline(root),None)
    for j in range(0,len(items),192):
        with tempfile.TemporaryDirectory(dir=directory) as folder:
            inspect(root,items[j:j+192],Path(folder),regional=True)
    data=attribution(root,items)
    for v,axis in zip(items,data,strict=True):
        v["gates"]=decide(v)
        v["recovered"]=repair(v)
        v["axes"]=axis["delta"]
        v["reading"]=(v["gates"]["retained"] or v["recovered"]) and protect(v["axes"],True)
    audit=dict(Counter(name for v in items for name in ("qualified","recovered","reading") if v[name]))
    flags=dict(Counter(key for v in items for key,ok in v["gates"].items() if ok))
    accepted=[v["id"] for v in items if v["reading"]]
    print(label,len(items),audit,flags,accepted,flush=True)
    save_json(directory/"reviewed.json",{"inputs":digest(file),"summary":audit,"gates":flags,
              "axes":specification(),"pool":accepted,"items":items})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label")
    a=p.parse_args()
    run(a.root,a.label)
