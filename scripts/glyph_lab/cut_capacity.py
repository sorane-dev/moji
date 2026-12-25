"""Oracle coverage of the donor bank. Never called by retrieval or generation.

Uses target programs, so this bounds what a geometry metric can award a
retrieval-only decoder. This utility must not choose which tests to run.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import numpy as np

from band_dictionary import Dictionary, GROUP, splits
from band_model import geometry
from cut_join_audit import truth
from metrics import save_json
from prepare import digest
from terminal_data import source


def capacity(programs,groups):
    data=defaultdict(list)
    for g in groups:
        key,points=geometry(programs[g["master"]],g)
        data[g["axis"],g["flip"],key].append((g["span"],points))
    index={k:(np.array([v[0] for v in pairs]),np.stack([v[1] for v in pairs]))
        for k,pairs in data.items()}
    def matches(prog,band):
        key,y=geometry(prog,band)
        available=index.get((band["axis"],band["flip"],key))
        if not available:
            return (False,False,False)
        spans,x=available
        distance=np.linalg.norm(x-y,axis=2)
        close=(distance.mean(1)<=.075)&(distance.max(1)<=.18)
        allowed=abs(np.log(spans/band["span"]))<=.32
        return (True,bool(close.any()),bool((close&allowed).any()))
    return matches


def audit(matches,lines,deps):
    total=[]
    paired=[]
    indices=[]
    for program in lines:
        options=[matches(program,q) for q in splits(program,deps)]
        total.extend(options)
        if options:
            indices.append(np.any(options,axis=0))
        pairs=[np.all([matches(program,s) for s in p["parts"]],axis=0) for p in truth(program,deps)]
        if pairs:
            paired.append(np.any(pairs,axis=0))
    return {k:[len(x),*np.asarray(x,dtype=int).sum(0).tolist()]
        for k,x in (("regions",total),("eligible",indices),("pairs",paired))}


def run(root,parts):
    net=Dictionary(root)
    matches=capacity(net.prog,net.entries)
    for part in parts:
        _,lines,deps,_=source(root,part)
        out=audit(matches,lines,deps)
        print(part,len(lines),out,flush=True)
        save_json(root/GROUP/"cuts"/f"coverage-{part}.json",dict(
            bank=digest(root/GROUP/"dictionary.json"),targets=digest(root/f"{part}.json"),result=out))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=("validation","test","confirm","reserve512"))
    a=p.parse_args()
    run(a.root,a.parts)
