"""Hide the start class of one vertical stroke in each training case.

The catalogue is only used for proposals. The training partition is made of
known MJ glyphs. Additional expanded programs provide same-typeface controls.
"""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from metrics import save_json
from prepare import ROOT,digest
from scale_data import teach
from terminal_data import SCALES,SIDE,crop,source
from outline import compile_otf

KEY="entries"
HEADS=(0,12,22,32)
PARTS=("train","validation","test","confirm","reserve512","peer","gj")
CAP=3
SEED=762021
PATCH=SIDE*SIDE*8
MIN_DY=12.
MAX_DX=6.


def geometry(pen):
    tokens=pen.split(":")
    if len(tokens)!=7 or tokens[0]!="1":
        return None
    head=int(tokens[1])
    x,y,u,v=map(float,tokens[3:])
    if abs(x-u)>MAX_DX or v-y<MIN_DY or min(x,y)<0 or max(x,y)>200:
        return None
    return head,x,y,u,v


def spots(programs,part):
    rng=np.random.default_rng(SEED)
    for i,program in enumerate(programs):
        lines=program.split("$")
        if len(lines)<2:
            continue
        strokes=[]
        for j,pen in enumerate(lines):
            item=geometry(pen)
            if not item:
                continue
            h,*coords=item
            if h not in HEADS and part!="gj":
                continue
            label=HEADS.index(h) if h in HEADS else -1
            strokes.append((i,j,label,h,*coords))
        if part=="train" and len(strokes)>CAP:
            for key in sorted(rng.choice(len(strokes),CAP,replace=False)):
                yield strokes[key]
        else:
            yield from strokes


def rewrite(program,k,code):
    lines=program.split("$")
    if not 0<=k<len(lines) or geometry(lines[k]) is None or code not in HEADS:
        raise ValueError("invalid vertical intervention")
    item=lines[k].split(":")
    item[1]=str(code)
    lines[k]=":".join(item)
    return "$".join(lines)


def alternatives(program,k):
    lines=program.split("$")
    if len(lines)<2:
        raise ValueError("missing surrounding strokes")
    return [rewrite(program,k,h) for h in (0,32)]+["$".join(lines[:k]+lines[k+1:])]


def config(root,part):
    if part not in PARTS:
        raise ValueError("unknown master")
    return {"catalogue":digest(root/part/"manifest.json"),"part":part,"seed":SEED,"cap":CAP,
        "min_height":MIN_DY,"max_tilt":MAX_DX,"levels":list(SCALES),"crop":SIDE,"heads":list(HEADS),
        "binary":digest(ROOT/"target/release/examples/glyph_lab_otf")}


def tiles(programs,deps,observed,records,offset):
    people=records[:,0].astype(int)-offset
    x,y=records[:,4],records[:,5]
    variants=[a for i,k,*_ in records for a in alternatives(programs[int(i)],int(k))]
    ink,_,clip=compile_otf({"glyphs":variants,"dependencies":deps,"weight":400},SCALES)
    valid=np.ones(len(records),bool)
    planes=[]
    for s in SCALES:
        for gid in clip[s]:
            valid[(gid-1)//3]=False
        planes.extend(crop(ink[s][j::3],x,y) for j in range(3))
        planes.append(crop(observed[s][people],x,y))
    return np.stack(planes,axis=1),valid


def build(root,part):
    dest=root/KEY/part
    dest.mkdir(parents=True,exist_ok=False)
    rows,programs,deps,font=source(root,part)
    records=np.asarray(list(spots(programs,part)),np.float64)
    n=len(records)
    begin=monotonic()
    ids=records[:,0].astype(int)
    binary=dest/"patches.raw"
    good=np.ones(n,bool)
    print("entries",part,n,flush=True)
    with binary.open("wb") as stream:
        for lo in range(0,len(rows),896):
            hi=min(lo+896,len(rows))
            a,b=np.searchsorted(ids,[lo,hi])
            teacher=Master(font,rows[lo:hi])
            observed={s:teach(teacher,s) for s in SCALES}
            for j in range(a,b,144):
                end=min(j+144,b)
                patches,good[j:end]=tiles(programs,deps,observed,records[j:end],lo)
                stream.write(patches.tobytes())
            if lo%(896*4)==0 or hi==len(rows):
                print(part,b,n,round(monotonic()-begin,2),flush=True)
    form=dest/"rows.npz"
    np.savez_compressed(form,records=records,valid=good)
    if binary.stat().st_size!=n*PATCH:
        raise ValueError("truncated inputs")
    target=dest/"targets.tsv"
    eligible=np.flatnonzero(good&(records[:,2]>=0))
    if part=="train":
        np.savetxt(target,np.column_stack((eligible,records[eligible,2])),fmt="%d",delimiter="\t")
    save_json(dest/"index.json",{"config":config(root,part),"total":n,"rows":digest(form),
        "tiles":digest(binary),"targets":digest(target) if part=="train" else None,
        "counts":np.bincount(records[eligible,2].astype(int),minlength=4).tolist(),
        "eligible":len(eligible),"glyphs":len(rows),"invalid":int((~good).sum())})


def dataset(root,part,*,verify=False):
    folder=root/KEY/part
    info=read(folder/"index.json")
    if (info["config"]!=config(root,part) or digest(folder/"rows.npz")!=info["rows"]
        or (verify and digest(folder/"patches.raw")!=info["tiles"])
        or (folder/"patches.raw").stat().st_size!=info["total"]*PATCH
        or (part=="train" and digest(folder/"targets.tsv")!=info["targets"])):
        raise ValueError("modified training data or rendering pipeline")
    with np.load(folder/"rows.npz",allow_pickle=False) as a:
        return info,a["records"],a["valid"]


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=PARTS)
    a=p.parse_args()
    for part in a.parts:
        build(a.root,part)
