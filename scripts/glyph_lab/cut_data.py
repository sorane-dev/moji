"""Train an image-only part locator, using disjoint stroke groups of MJ as labels.

Every input has both directions. Axis 0 is transposed so that all cuts can
be expressed as a row location. The second side uses the same coordinate.
Reference images in the test groups are never accompanied by labels on disk.
"""
import argparse
from pathlib import Path

import numpy as np

from band_dictionary import GROUP, config
from comparison import read
from highres import images
from metrics import save_json
from prepare import digest

SIDE=64
LIMIT=4.7
STYLES=("ref","src","dst")


def raster(raw):
    if raw.dtype!=np.uint8 or raw.ndim!=3 or raw.shape[1:]!=(128,128):
        raise ValueError("expected 128px images")
    small=np.empty((len(raw),SIDE,SIDE),np.uint8)
    for j in range(0,len(raw),250):
        source=raw[j:j+250]
        sums=source.reshape(len(source),SIDE,2,SIDE,2).sum((2,4),dtype=np.uint16)
        small[j:j+len(source)]=(sums+2)//4
    return np.stack((small.transpose(0,2,1),small),axis=1)


def targets(n,rows):
    values=np.zeros((n,2,SIDE,2),np.uint8)
    error=np.full(values.shape,LIMIT,dtype=np.float32)
    centers=(np.arange(SIDE)+.5)*(200/SIDE)
    for r in rows:
        i,a,b=r["master"],r["axis"],r["flip"]
        position=(200.-r["span"]) if b else r["span"]
        distance=abs(centers-position)
        prior=error[i,a,:,b]
        use=distance<prior
        count=len(r["idx"])
        if count<2 or count>28 or r["gap"]<0 or a not in (0,1) or b not in (0,1):
            raise ValueError("invalid band label")
        values[i,a,use,b]=count
        prior[use]=distance[use]
    return values


def build(root,style):
    directory=root/GROUP/"cuts"/style
    directory.mkdir(parents=True,exist_ok=True)
    file=root/GROUP/"dictionary.json"
    table=read(file)
    if table["config"]!=config(root):
        raise ValueError("incoming training data changed")
    views=list(STYLES) if style=="mixed" else [style]
    n=len(read(root/"train/manifest.json")["rows"])
    y=targets(n,table["table"])
    hashes={}
    with (directory/"images.raw").open("xb") as source,(directory/"cuts.raw").open("xb") as labels:
        for key in views:
            raw=images(root/"train",key,128)
            x=raster(raw)
            if x.shape!=(n,2,SIDE,SIDE):
                raise ValueError("wrong input population")
            hashes[key]=digest(root/"train"/f"{key}128.raw")
            x.tofile(source)
            y.tofile(labels)
    spec={"views":hashes,"dictionary":digest(file),"n":n*2*len(views),"width":LIMIT,
          "inputs":digest(directory/"images.raw"),"labels":digest(directory/"cuts.raw")}
    save_json(directory/"data.json",spec)
    print(style,n,n*len(views)*2,"positive cells",np.count_nonzero(y),"fraction",float((y>0).mean()),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("styles",nargs="+",choices=(*STYLES,"mixed"))
    q=p.parse_args()
    for style in q.styles:
        build(q.root,style)
