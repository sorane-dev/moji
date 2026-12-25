"""Compare finished outlines to the reference on disjoint raster grids and curves."""
import argparse
from pathlib import Path

from comparison import read
from continuum_data import EXTERNAL
from cross_size import more_sizes
from grid_data import UNTOUCHED
from highres import ACGJM
from metrics import save_json
from panels_data import collection
from prepare import digest
from scale_collect import PANELS
from scale_data import INTERMEDIATE
from vector_distance import TOOL,aggregate,review

TESTS={"transfer":INTERMEDIATE,"heldout":UNTOUCHED,"external":EXTERNAL}


def evaluate(teacher,font,dest,order,groups=TESTS):
    available=set(PANELS)
    config={"order":order,"font":digest(font),"boundary":digest(TOOL),"source":digest(ACGJM),
            "sizes":{k:list(v) for k,v in groups.items()}}
    report=dest/"curve.json"
    if report.exists():
        record=read(report)
        if record["config"]!=config:
            raise ValueError("curve evaluation input changed")
        return record["summary"]
    summary={}
    dest.mkdir(exist_ok=True,parents=True)
    for key,sizes in groups.items():
        if set(sizes)&available:
            raise ValueError("evaluation grids overlap")
        available.update(sizes)
        held=more_sizes(teacher,font,teacher.ids,sizes)
        save_json(dest/f"{key}.json",held)
        summary[key]=held["passed"]
    geom=review(ACGJM,teacher.gids,font,teacher.ids)
    stats=aggregate(geom)
    summary.update({k:round(stats[k]["mean"],8)
           for k in ("mean","p95","peak","angle","vector_iou","commands_out")})
    save_json(report,{"config":config,"summary":summary,"metrics":stats,"rows":geom})
    return summary


def baseline(root,part,name):
    folder=root/"panels"/part/name
    teacher,order=collection(root,part)
    doc=read(folder/"report.json")
    font=folder/"local.otf"
    if doc["font"]!=digest(font) or doc["config"]["order"]!=order:
        raise ValueError("wrong panel selection")
    print(part,name,doc["summary"],evaluate(teacher,font,folder/"curve",order),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("gj","validation","independent","reserve"))
    p.add_argument("runs",nargs="+")
    a=p.parse_args()
    for key in a.runs:
        baseline(a.root,a.part,key)
