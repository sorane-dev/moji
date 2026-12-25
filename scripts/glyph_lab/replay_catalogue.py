"""Repeat the entire PNG request/export pipeline, apart from the cached study."""

import argparse
from pathlib import Path
import time

import numpy as np
import torch

from adaptive import ranking
from comparison import read
from metrics import save_json
from prepare import digest
from qa_data import load
from replay_sparse import single,PROFILES
from replay_specimen import programs


def verify(root, runtime, out, budget, *,clean=False,edge=False):
    start=time.monotonic()
    _,teacher,_=load(root,"gj")
    group={name:i for i,name in enumerate(teacher.ids)}
    if len(group)!=len(teacher.ids) or len(group)!=2709:
        raise ValueError("incomplete GJ input")
    count=round(len(group)*budget/100)
    mode="ask-edge" if edge else "ask-clean" if clean else "ask-print"
    asked,entry,comparisons,unresolved=single(out,runtime,mode,teacher,group,count,keep=out)
    proof=root/f"proof-edge{budget:03}" if edge else root/f"proof-clean{budget:03}" if clean else root/f"proof-safe{budget:03}"
    otf=proof/"gj-local-preview.otf"
    doc=read(proof/"manifest.json")
    if doc["method"]!=mode or digest(otf)!=doc["font"] or doc["glyphs"]!=len(group) or doc["budget"]!=budget:
        raise ValueError("invalid reference export")
    plan=read(root/"peer-bridge/gj/requests.json")
    order=ranking(np.asarray(plan["scores"]))
    levels=PROFILES[mode][1]
    flat=np.argsort(order.ravel())[:count]
    expected=[(teacher.ids[q//len(levels)],levels[q%len(levels)]) for q in flat]
    if order.tolist()!=plan["rank"] or expected!=asked:
        raise ValueError("request selection differs from study")
    source=programs(otf,range(len(group)))
    diff=[k for k,data in zip(group,source,strict=True) if entry[k]!=data]
    result={"glyphs":len(group),"requested":len(asked),"measured":comparisons,"unresolved":unresolved,"program_differences":diff,
            "source":doc["font"],"otf":digest(out/"result/local-preview.otf"),"runtime":digest(runtime/"bundle.json"),
            "requests":digest(out/"result/requests.csv"),"seconds":round(time.monotonic()-start,2)}
    save_json(out/"verified.json",result)
    print(result,flush=True)
    if diff or comparisons!=len(group)+count or unresolved!=doc["glyphs"]-doc["stats"]["observed"]:
        raise ValueError("export differs from the cached run")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("runtime",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--budget",type=int,default=125)
    p.add_argument("--clean",action="store_true")
    p.add_argument("--edge",action="store_true")
    a=p.parse_args()
    torch.set_num_threads(1)
    a.out.mkdir(parents=True,exist_ok=False)
    verify(a.root,a.runtime,a.out,a.budget,clean=a.clean,edge=a.edge)
