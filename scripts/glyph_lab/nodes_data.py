"""Train a subpixel vertex detector on known TrueType masters.

Input tiles and their locations are chosen by image content alone. Sampling
negatives is train-only. No glyph ID, component ID or reference vector enters
the classifier or the test-time proposal code.
"""
import argparse
from hashlib import sha256
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from fidelity import Master
from highres import ACGJM
from metrics import save_json
from outline import set_origin
from prepare import digest,render
from transfer_data import GROUP as PEER,inventory

SIDE=512
UNIT=4
TILE=20
BLOCK=4
LABELS=8
MARGIN=(TILE-BLOCK)//2
GROUP="nodes"
SHIFTS=((0,0),(1,2),(3,1),(2,3),(1,1),(3,2),(0,3),(2,0))
SEED=621167
OFFSET=4*int(round(.88*SIDE))-2
# Translation in 26.6 pixels used by set_origin. Image row h on the
# quarter-pixel lattice has true y = h/4 + 1/16.
DY=round(64*(round(.88*SIDE)-.88*SIDE))
REMAINDER=round(.88*SIDE)-DY/64 - OFFSET/4


def blocks(ink,origin=(0,0)):
    """Keep tiles within one pixel of an ink transition including sharp corners."""
    if (ink.shape!=(SIDE,SIDE) or ink.dtype!=np.uint8 or len(origin)!=2 or
        any(not 0<=v<BLOCK for v in origin)):
        raise ValueError("need an aligned coverage image")
    y,x=origin
    h=SIDE//BLOCK+1
    grid=np.pad(ink,((MARGIN+y,MARGIN+BLOCK-y),(MARGIN+x,MARGIN+BLOCK-x)))
    # An edge crossing a tile boundary must activate both adjacent tiles.
    windows=np.lib.stride_tricks.sliding_window_view(grid,(TILE,TILE))[::BLOCK,::BLOCK]
    local=windows[:,:,MARGIN-1:-MARGIN+1,MARGIN-1:-MARGIN+1]
    if local.shape!=(h,h,BLOCK+2,BLOCK+2):
        raise ValueError("tile alignment changed")
    use=(local.max((2,3))>0)&(local.min((2,3))<255)
    i,j=np.nonzero(use)
    return np.column_stack((i*BLOCK-y,j*BLOCK-x)),windows[i,j]


def examples(teacher,k,shift=(0,0)):
    """Render training input. A shifted label is measured, never interpolated."""
    f=teacher.face
    if f.units_per_EM!=UNIT*SIDE:
        raise ValueError("supervision needs the 2048-unit training font")
    set_origin(f,SIDE)
    y,x=shift
    if x or y:
        f.set_transform(ft.Matrix(65536,0,0,65536),ft.Vector(x*16,DY-y*16))
    return render(f,teacher.gids[k],SIDE,[])


def vertices(teacher,k,shift=(0,0)):
    """Reference used during training and independent scoring only."""
    f=teacher.face
    if f.units_per_EM!=UNIT*SIDE:
        raise ValueError("wrong teacher grid")
    set_origin(f,SIDE)
    f.set_pixel_sizes(0,SIDE)
    f.load_glyph(teacher.gids[k],ft.FT_LOAD_NO_HINTING|ft.FT_LOAD_NO_BITMAP)
    g=f.glyph.outline
    points=np.asarray(g.points)-np.array([0,DY])
    if points.ndim!=2 or not len(points) or np.any(points%16):
        raise ValueError("off-grid font")
    xy=points//16
    coords=np.column_stack((OFFSET-xy[:,1],xy[:,0]))+np.asarray(shift)
    on=np.asarray(g.tags)&1
    indices=np.arange(len(coords))
    left=indices-1
    right=indices+1
    for begin,end in zip([0,*np.add(g.contours[:-1],1)],g.contours,strict=True):
        left[begin]=end
        right[end]=begin
    take=on.astype(bool)
    rel=coords[np.column_stack((left,right))[take]]-coords[take,None,:]
    lengths=np.linalg.norm(rel,axis=2)
    tangent=rel/np.maximum(lengths[:,:,None],1.)
    dirs=np.rint(128+127*tangent.reshape(-1,4))
    sizes=np.rint(np.minimum(255,28*np.log2(1+lengths/4)))
    family=2*on[left[take]]+on[right[take]]
    p=coords[take]
    phase=1+(p[:,0]%UNIT)*UNIT+(p[:,1]%UNIT)
    return p,np.column_stack((phase,family,dirs,sizes)).astype(np.uint8)


def encode(starts,positions,attributes):
    if (starts.ndim!=2 or starts.shape[1]!=2 or positions.ndim!=2 or positions.shape[1]!=2
        or attributes.shape!=(len(positions),LABELS)):
        raise ValueError("invalid vertex metadata")
    index={tuple(start):j for j,start in enumerate(starts)}
    if len(index)!=len(starts):
        raise ValueError("duplicate tile")
    result=np.zeros((len(starts),BLOCK,BLOCK,LABELS),np.uint8)
    if len(starts):
        origin=starts[0]%BLOCK
        pos=positions//UNIT
        offsets=(pos-origin)%BLOCK
        for block,(y,x),data in zip(pos-offsets,offsets,attributes,strict=True):
            j=index.get(tuple(block))
            if j is not None and not result[j,y,x,0]:
                result[j,y,x]=data
    return result


def sample(teacher,k,shift,rng):
    raw=examples(teacher,k,shift)
    starts,tiles=blocks(raw,tuple(rng.integers(0,BLOCK,2)))
    pos,codes=vertices(teacher,k,shift)
    labels=encode(starts,pos,codes)
    positive=(labels[:,:,:,0]>0).any((1,2))
    yes=np.flatnonzero(positive)
    no=np.flatnonzero(~positive)
    count=min(len(no),max(12,2*len(yes)))
    # Include bends and rounded ends among the negative controls.
    center=tiles[no,MARGIN-1:-MARGIN+1,MARGIN-1:-MARGIN+1].astype(float)/255.
    a=np.diff(center,axis=1)[:,:,:-1]
    b=np.diff(center,axis=2)[:,:-1]
    strength=np.sqrt(np.maximum(0,(a*a).sum((1,2))*(b*b).sum((1,2))-(a*b).sum((1,2))**2))
    weight=.18+np.minimum(1.,strength)
    neg=rng.choice(no,count,replace=False,p=weight/weight.sum()) if count else []
    idx=np.concatenate([yes,neg]).astype(int)
    return raw,tiles[idx],labels[idx],len(pos),len(yes)


def run(root,n):
    if not 1<=n<=len(SHIFTS):
        raise ValueError("invalid augmentation count")
    directory=root/GROUP/f"fit-{n}"
    directory.mkdir(parents=True,exist_ok=False)
    settings=inventory(root,"fit")
    names=settings["ids"]["fit"]
    teacher=Master(ACGJM,[{"id":name} for name in names])
    rng=np.random.default_rng(SEED)
    count=positive=points=matched=0
    start=monotonic()
    inp=directory/"images.raw"
    out=directory/"labels.raw"
    with inp.open("xb") as images,out.open("xb") as labels:
        for i,name in enumerate(names):
            for shift in SHIFTS[:n]:
                raw,tiles,y,num,pos=sample(teacher,i,shift,rng)
                if shift==(0,0) and sha256(raw.tobytes()).hexdigest()!=settings["hashes"][name]:
                    raise ValueError("changed training image")
                tiles.tofile(images)
                y.tofile(labels)
                count+=len(tiles)
                positive+=pos
                points+=num
                matched+=int(np.count_nonzero(y[:,:,:,0]))
            if (i+1)%100==0 or i+1==len(names):
                print(i+1,count,positive,matched,points,round(monotonic()-start,2),flush=True)
    save_json(directory/"manifest.json",{"images":digest(inp),"labels":digest(out),"seed":SEED,
              "source":digest(ACGJM),"split":digest(root/PEER/"partition.json"),
              "shifts":SHIFTS[:n],"glyphs":len(names),"patches":count,"positive":positive,
              "vertices":points,"covered":matched,"side":SIDE,"tile":TILE,"block":BLOCK})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--shifts",type=int,default=4)
    a=p.parse_args()
    run(a.root,a.shifts)
