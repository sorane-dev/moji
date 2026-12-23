"""Shortlist template matches without reading a reference outline or an evaluation label."""
import argparse
from pathlib import Path
import numpy as np
from band_dictionary import GROUP,Dictionary,splits
from band_model import Model,MEASURES
from comparison import read
from highres import images
from metrics import save_json
from prepare import digest
from terminal_data import source
from band_fit import TOLERANCE


def seed(root,label):
    rows,source_text,deps,_=source(root,"gj")
    folder=root/"catalogue/complete"/label
    f=folder/"report.json"
    doc=read(f)
    book=read(folder/"proposals.json")
    if digest(f)!=book["audit"] or [v["id"] for v in doc["rows"]]!=[v["id"] for v in rows]:
        raise ValueError("wrong starting catalogue")
    for v in book["items"]:
        k=v["master"]
        if rows[k]["id"]!=v["id"] or source_text[k]!=v["original"]:
            raise ValueError("unexpected seed change")
        source_text[k]=v["candidate"]
    if [r["program"] for r in doc["rows"]]!=source_text:
        raise ValueError("incomplete seed")
    return rows,source_text,deps,digest(f)


def targets(root,label):
    rows,programs,deps,token=seed(root,label)
    ref=images(root/"gj","ref",128)
    eligible=[(i,b) for i,p in enumerate(programs) if not rows[i]["cursive"]
              for b in splits(p,deps,tolerance=TOLERANCE)]
    return rows,programs,deps,token,ref,eligible


def search(root,section,epoch,label):
    rows,_,_,token,ref,eligible=targets(root,label)
    net=Dictionary(root)
    model=Model(root,section,epoch)
    records=[{"i":i,"id":rows[i]["id"],"query":q} for i,q in eligible]
    path=model.out/f"gj-{label}.json"
    data=model.lookup(net,[(ref[i],q) for i,q in eligible],metrics=MEASURES)
    for key,table in data.items():
        stats=np.asarray([x[0][2] for x in table if x])
        print(key,len(stats),[int(np.count_nonzero(stats>=v)) for v in (.8,.85,.90,.95)],flush=True)
        for entry,hits in zip(records,table,strict=True):
            entry[key]=hits
    save_json(path,dict(config=model.config,source=token,subset=digest(root/"gj/manifest.json"),
                        dictionary=digest(root/GROUP/"dictionary.json"),rows=records))
    print("indexed",len(records),len(set(i for i,x in eligible)),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("model")
    p.add_argument("epoch",type=int)
    p.add_argument("--label",default="reading")
    a=p.parse_args()
    search(a.root,a.model,a.epoch,a.label)
