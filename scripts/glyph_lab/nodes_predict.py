"""Locate quarter-pixel vertices in single input masks without any font data."""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from nodes_data import blocks,BLOCK,SIDE,TILE,UNIT
from prepare import ROOT
from scipy.special import softmax

BINARY=ROOT/"target/release/examples/glyph_nodes"
COLS=28
BATCH=512
CUTOFF=-6.


def readout(tiles,weights,*,device="wgpu"):
    if (tiles.ndim!=3 or tiles.shape[1:]!=(TILE,TILE) or tiles.dtype!=np.uint8
        or not len(tiles) or device not in ("wgpu","flex")):
        raise ValueError("bad location request")
    with tempfile.TemporaryDirectory() as name:
        d=Path(name)
        tiles.tofile(d/"input")
        subprocess.run([BINARY,"--input",d/"input","--out",d/"output",
            "--initial",weights,"--batch",str(BATCH),"--device",device],check=True)
        y=np.fromfile(d/"output","<f4").reshape(len(tiles),BLOCK,BLOCK,COLS)
    if not np.isfinite(y).all():
        raise ValueError("model returned non-finite values")
    return y


def unroll(y,starts,threshold=CUTOFF):
    if y.shape!=(len(starts),BLOCK,BLOCK,COLS) or starts.shape!=(len(starts),3):
        raise ValueError("missing node locations")
    score=y[:,:,:,1]-y[:,:,:,0]
    idx,row,col=np.nonzero(score>=threshold)
    grid=starts[idx].copy()
    grid[:,1:]+=np.column_stack((row,col))
    return grid,y[idx,row,col]


def interval(ids,k):
    lo,hi=np.searchsorted(ids,[k,k+1])
    return slice(lo,hi)


def decode(grid,logits):
    if grid.shape!=(len(logits),3) or logits.shape!=(len(grid),COLS):
        raise ValueError("unmatched point predictions")
    if np.any(np.diff(grid[:,0])<0):
        raise ValueError("unsorted glyph index")
    phases=softmax(logits[:,2:18],axis=1)
    choice=np.argmax(phases,axis=1)
    phase=np.column_stack((choice//UNIT,choice%UNIT))
    anchor=grid[:,1:]*UNIT+phase
    kinds=softmax(logits[:,18:22],axis=1)
    pair=logits[:,22:26].reshape(-1,2,2).astype(float)
    direction=pair/np.maximum(1e-6,np.linalg.norm(pair,axis=2,keepdims=True))
    length=2.**np.clip((logits[:,26:28]*112+128)/28,0,9)-1
    return {"id":grid[:,0],"points":anchor,"score":logits[:,1]-logits[:,0],
            "direction":direction,"length":length,"confidence":phases.max(axis=1),
            "kind":kinds.argmax(axis=1),"probability":kinds.max(axis=1)}


def tiles_for(raw,origin=(0,0)):
    if raw.ndim!=3 or raw.shape[1:]!=(SIDE,SIDE) or raw.dtype!=np.uint8:
        raise ValueError("expected 512px uint8 images")
    parts=[]
    crops=[]
    for j,img in enumerate(raw):
        starts,tiles=blocks(img,origin)
        parts.append(np.column_stack((np.full(len(tiles),j),starts)))
        crops.append(tiles)
    return np.concatenate(parts),np.concatenate(crops)


def infer(raw,weights,*,device="wgpu",origin=(0,0)):
    indices,tiles=tiles_for(raw,origin)
    if not len(tiles):
        return np.empty((0,3),int),np.empty((0,COLS),np.float32)
    return unroll(readout(tiles,weights,device=device),indices)
