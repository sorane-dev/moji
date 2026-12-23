"""Learn the 24/48px raster phase from translated training masters.

A shift by one native pixel is an exact 3/64 (or 6/64) destination pixel.
Filter incomplete crops instead of constructing black pixels outside the
original image. Split at master level before any augmentation.
"""

import argparse
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from cell_data import labels, select, translate
from critical import RING,sensitive,windows
from fidelity import Master
from highres import ACGJM
from metrics import save_json
from micro_data import CHUNK, SIDE, SMALL, WIDTH, crops, exact
from prepare import digest
from scale_data import teach
from transfer_data import GROUP as PARENT, inventory

GROUP="phase"
SEED=173494
BAND=7
CAP=24


def phases(n=161):
    choices=[(y,x) for y in range(-10,11) for x in range(-10,11) if y or x]
    if not 1<=n<=len(choices)+1:
        raise ValueError("bad translation count")
    order=np.random.default_rng(SEED).permutation(len(choices))
    return [(0,0),*(choices[j] for j in order[:n-1])]


def inside(idx,shift,s):
    # In the unshifted 512px image, a translated query must have its
    # complete context. Keep unshifted border cases for ordinary inference.
    ok=np.ones(len(idx[0]),bool)
    for dx,p in zip(shift,idx[1:],strict=True):
        center=np.rint((p+0.5)*(SIDE/s)).astype(int)-dx
        ok&=(center>=WIDTH[s]//2)&(center<=SIDE-WIDTH[s]//2)
    return tuple(p[ok] for p in idx)


def sample(teacher,raw,s,i,j,shift,rng):
    _,idx=select(raw,s,BAND,CAP,rng)
    if any(shift):
        idx=inside(idx,shift,s)
    if not len(idx[0]):
        return None
    tiles,pos=crops(raw,idx,s)
    area=exact(tiles,pos,s)
    features=np.column_stack([pos,area,idx[0]+i,np.full(len(pos),j)]).astype("<f4")
    ref=labels(teacher,s,shift,SIDE)
    near=windows(ref,idx)
    speck=(near[:,RING]<128).all(1)&(near[:,4]>=128)
    response=np.column_stack([ref[idx],sensitive(near),speck]).astype(np.uint8)
    return {"patches":tiles,"queries":features,"labels":response}


def build(root,n):
    start=monotonic()
    ids=inventory(root,"fit")["ids"]["fit"]
    shifts=phases(n)
    meta={"split":digest(root/PARENT/"partition.json"),"source":digest(ACGJM),
          "renderer":list(ft.version()),"shifts":shifts,"band":BAND,"cap":CAP,
          "seed":SEED,"glyphs":len(ids)}
    folder=root/GROUP/str(n)
    rng={s:np.random.default_rng(SEED+s) for s in SMALL}
    counts={s:0 for s in SMALL}
    for s in SMALL:
        (folder/str(s)).mkdir(parents=True,exist_ok=False)
    for i in range(0,len(ids),CHUNK):
        teacher=Master(ACGJM,[{"id":name} for name in ids[i:i+CHUNK]])
        base=teach(teacher,SIDE)
        for j,shift in enumerate(shifts):
            raw=translate(base,shift) if j else base
            if not i and j<3 and not np.array_equal(raw[:,11:-11,11:-11],labels(teacher,SIDE,shift,SIDE)[:,11:-11,11:-11]):
                raise ValueError("label alignment failed")
            for s in SMALL:
                fields=sample(teacher,raw,s,i,j,shift,rng[s])
                if fields is None:
                    continue
                for name,data in fields.items():
                    with (folder/str(s)/name).open("ab") as f:
                        data.tofile(f)
                counts[s]+=len(fields["patches"])
        print(i+len(teacher.ids),counts,round(monotonic()-start,2),flush=True)
    for s in SMALL:
        here=folder/str(s)
        hashes={k:digest(here/k) for k in ("patches","queries","labels")}
        save_json(here/"manifest.json",{"config":meta,"size":s,"count":counts[s],"files":hashes})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--count",type=int,default=161)
    a=p.parse_args()
    build(a.root,a.count)
