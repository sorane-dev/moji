"""Independent PNG replay of adaptive plans and predicted-only CFF programs."""
import argparse
import tempfile
import time
from pathlib import Path

import torch
from comparison import read
from metrics import save_json
from panels_budget import allowance
from panels_data import LEVELS
from prepare import digest
from qa_data import load
from replay_sparse import request_file,single
from replay_specimen import programs,photos,REGRESSION
from report_review import measured
from specimen import VIRTUAL,build


def verify(root,runtime,out,policy,budget):
    start=time.monotonic()
    _,teacher,order=load(root,"gj")
    group={name:i for i,name in enumerate(teacher.ids)}
    if len(group)!=2709 or list(group)!=sorted(group):
        raise ValueError("wrong GJ order")
    trial,=(x for x in measured(root) if x["part"]=="gj" and x["budget"]==budget
            and x["policy"]==policy and x["limit"]==.003)
    source=root/trial["report"]
    doc=read(source)
    plan=source.with_name("requests.csv")
    if order!=doc["config"]["order"]:
        raise ValueError("study uses a different inventory")
    if policy=="pixels":
        mode="ask-cost"
        count=allowance(read(root/"panels/selection.json")["fixed"],budget,len(group))
    else:
        mode="ask-panels"
        count=round(budget*len(group))
    expected=request_file(plan,group,LEVELS,trial["count"],pixels=count if mode=="ask-cost" else None)
    asked,entry,n,unresolved=single(out,runtime,mode,teacher,group,count,keep=out)
    compiled=programs(source.with_name("local.otf"),range(len(group)))
    diff=[k for k,data in zip(group,compiled,strict=True) if entry[k]!=data]
    result={"glyphs":len(group),"requested":len(asked),"measured":n,"unresolved":unresolved,
            "program_differences":diff,"same_plan":expected==asked,
            "source":doc["font"],"otf":digest(out/"result/local-preview.otf"),
            "runtime":digest(runtime/"bundle.json"),"trial":digest(source),
            "plan":digest(out/"result/requests.csv"),"seconds":round(time.monotonic()-start,2)}
    save_json(out/"verified.json",result)
    print(result,flush=True)
    if (diff or asked!=expected or n!=len(group)+len(expected) or
          unresolved!=len(group)-trial["observed"]):
        raise ValueError("PNG pipeline differs from study")


def predicted(root,runtime,out,mode):
    _,teacher,_=load(root,"gj")
    key=VIRTUAL[mode]
    base=root/("virtual" if key=="mean" else f"virtual-{key}")/"gj"
    doc=read(base/"export.json")
    ref=base/"local.otf"
    if digest(ref)!=doc["font"] or doc["config"]["model"]["recipe"]!=key:
        raise ValueError("wrong predicted font")
    sample=list(dict.fromkeys([teacher.ids.index(k) for k in REGRESSION]+list(range(42))))
    paths=photos(teacher,mode,[512],sample,out)
    changes={}
    for name,order in (("regular",list(range(len(sample)))),("reverse",list(reversed(range(len(sample))))),("single",[0])):
        expected=programs(ref,[sample[k] for k in order])
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            folder=Path(tmp)/"font"
            build(runtime,mode,[paths[i] for i in order],folder)
            manifest=read(folder/"manifest.json")
            otf=folder/"local-preview.otf"
            if manifest["sha256"]!=digest(otf) or len(manifest["rows"])!=len(order):
                raise ValueError("invalid replay")
            actual=programs(otf,range(len(order)))
            changes[name]=[paths[i].name for i,a,b in zip(order,expected,actual,strict=True) if a!=b]
    report={"mode":mode,"n":len(sample),"mismatches":changes,"font":doc["font"],
            "runtime":digest(runtime/"bundle.json")}
    print(report)
    save_json(out/"verified.json",report)
    if any(changes.values()):
        raise ValueError("predicted outlines changed")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("runtime",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--policy",choices=("pixels","adaptive",*VIRTUAL),default="adaptive")
    p.add_argument("--budget",type=float,default=4)
    a=p.parse_args()
    torch.set_num_threads(1)
    a.out.mkdir(parents=True,exist_ok=False)
    if a.policy in VIRTUAL:
        predicted(a.root,a.runtime,a.out,a.policy)
    else:
        verify(a.root,a.runtime,a.out,a.policy,a.budget)
