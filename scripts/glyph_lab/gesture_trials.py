"""Test predicted dot and curve replacements on actual flagged GJ strokes."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from gesture_data import GROUP,read_data
from gesture_shape import estimates,substitute,variants
from prepare import digest
from terminal_data import source
from variant_controls import first,check

MODELS=("forest-paired-0","shape-paired-0")
BINARY="binary-paired-0"
DEPTH=3


def setup(root,model):
    return {"models":{k:digest(root/GROUP/k/"metrics.json") for k in (model,BINARY)},
            "depth":DEPTH,"version":1}


def generate(root,model):
    _,m,v,names=read_data(root,"gj")
    data=m,v,names
    z,valid,accepted=estimates(root,model,data,"gj")
    _,_,detected=estimates(root,BINARY,data,"gj")
    rows,lines,_,_=source(root,"gj")
    if names!=[r["id"] for r in rows]:
        raise ValueError("gesture row ordering")
    used=set()
    cases=[]
    for j in np.flatnonzero(valid&(m[:,-1]!=0)):
        i,k=map(int,m[j,:2])
        program=lines[i]
        p=program.split("$")[k]
        for q,d in variants(p,z[j],depth=DEPTH,offsets=True,material=True):
            if p==q:
                continue
            value=substitute(program,k,q)
            if (i,value) in used:
                continue
            used.add((i,value))
            good=bool(accepted[j] and d["rank"]<=2 and d["likelihood"]>=.10)
            cases.append({"id":names[i],"master":i,"original":program,"candidate":value,
                "pen":k,"prior":[p],"new":q,"kind":"gesture","qualified":good,"approved":False,
                "cursive":False,"group":"unreviewed","score":d["likelihood"],
                "model":model,"geometry":d,"flag":int(m[j,-1]),"detected":bool(detected[j]),
                "alert":bool(accepted[j])})
    print(model,len(cases),Counter((r["flag"],r["qualified"]) for r in cases),flush=True)
    return cases


def run(root,model):
    spec=setup(root,model)
    folder=root/GROUP/model/"alternatives"
    first(root,folder,spec,generate(root,model))
    records=check(root,folder,spec,create=True)
    print("support",Counter((r["qualified"],r["evidence"]["supported"],r["variation"]["legacy"]["p1_count"]) for r in records),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("model")
    a=p.parse_args()
    run(a.root,a.model)
