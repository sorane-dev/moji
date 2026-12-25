"""Positive examples for paired retrieval. No proposals or GJ pixels in fit."""
import argparse
from pathlib import Path
import numpy as np
from band_dictionary import GROUP,config,feature
from comparison import read
from highres import images
from metrics import save_json
from prepare import digest

VIEWS=("ref","src","dst")


def build(root):
    base=root/GROUP
    source=base/"dictionary.json"
    spec=read(source)
    if spec["config"]!=config(root):
        raise ValueError("wrong MJ split")
    rows=spec["table"]
    d=base/"paired"
    d.mkdir(exist_ok=True)
    outputs={}
    for key in VIEWS:
        raw=images(root/"train",key,128)
        a=np.stack([feature(raw[row["master"]],row) for row in rows])
        if key=="ref":
            with np.load(base/"transfer.npz",allow_pickle=False) as f:
                if not np.array_equal(a,f["vectors"]):
                    raise ValueError("bank raster changed")
        file=d/(key+".raw")
        with file.open("xb") as fp:
            a.tofile(fp)
        print(key,a.shape,"empty",np.count_nonzero(a.max(1)==0),flush=True)
        outputs[key]=digest(file)
    save_json(d/"data.json",dict(parent=digest(source),n=len(rows),outputs=outputs))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    build(p.parse_args().root)
