"""Cross-check the variable-input trials on sizes that could never be requested."""
import argparse
from pathlib import Path

from comparison import read
from continuum_data import EXTERNAL
from cross_size import more_sizes
from fidelity import Master
from grid_data import UNTOUCHED
from highres import ACGJM
from large_input import QUERY,SIDE
from metrics import save_json
from peer_bridge import GROUP
from prepare import digest
from scale_data import INTERMEDIATE
from spectrum_data import HIDDEN,COMMON

EXTRA={"transfer":INTERMEDIATE,"reserved":UNTOUCHED,"external":EXTERNAL,
       "hidden":HIDDEN,"common":COMMON}


def run(root,profile):
    if profile=="peer1":
        path=root/"proof-peer1/gj-local-preview.otf"
        meta=root/"proof-peer1/manifest.json"
    else:
        path=root/GROUP/"gj"/f"{profile}.otf"
        meta=path.with_suffix(".json")
    if digest(path)!=read(meta)["font"]:
        raise ValueError("stale font")
    source=root/"gj/manifest.json"
    teacher=Master(ACGJM,read(source)["rows"])
    observed=set((*QUERY,SIDE))
    for name,sizes in EXTRA.items():
        if set(sizes)&observed:
            raise ValueError("overlap with inputs")
        folder=root/GROUP/"gj"/"extra"
        folder.mkdir(exist_ok=True)
        config={"font":digest(path),"meta":digest(meta),"order":digest(source),"teacher":digest(ACGJM),"sizes":list(sizes)}
        check=folder/f"{profile}-{name}.json"
        if not check.exists():
            result=more_sizes(teacher,path,teacher.ids,sizes)
            save_json(check,{"sources":config,**result})
        doc=read(check)
        if doc["sources"]!=config or set(map(int,doc["sizes"]))!=set(sizes):
            raise ValueError("stale unobserved measurements")
        count=len(teacher.ids)-len(set().union(*doc["changed"].values()))
        print(profile,name,count,"failures",sum(map(len,doc["changed"].values())),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("profiles",nargs="+",choices=("peer1","q100","q125","q150","safe125","clean125","edge125"))
    args=p.parse_args()
    for k in args.profiles:
        run(args.root,k)
