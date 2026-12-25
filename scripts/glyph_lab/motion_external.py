"""Lock a matched, cross-family test set before comparing predictions.

All target masters are held back until evaluation. Only the Regular images
and target CMAP coverage enter selection. Do not use this cohort for fitting,
weight calibration, or model ranking.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import random
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from comparison import read
from interpolation import SEMIBOLD
from metrics import save_json
from motion_data import FOLDER
from outline import set_origin,roundtrip
from prepare import SOURCES,digest,render,split
from study import PRECISE
from weight import master_files

NAMES={"other-noto":"Noto Serif CJK JP","shippori":"Shippori Mincho","zen":"Zen Old Mincho"}
N=448
SEED=287451
WEIGHTS={400:"Regular",500:"Medium",600:"SemiBold",700:"Bold"}


def paths(root,name):
    if name=="other-noto":
        fonts=master_files(root/"noto")|{600:SEMIBOLD}
        return {w:fonts[w] for w in WEIGHTS}
    family=NAMES[name].replace(" ","")
    folder=SOURCES/"fonts"/family.lower()
    return {w:folder/f"{family}-{tag}.ttf" for w,tag in WEIGHTS.items()}


def paths_digest(files):
    return {str(w):digest(file) for w,file in files.items()}


def prior(root):
    return [root/"noto"/p for p in ("train/manifest.json","validation/manifest.json","test/manifest.json",
                                    "finish/train/manifest.json","interpolation/selection.json")]


def select(root,n=N):
    parent=root/FOLDER/"sets"
    table=root.parent/"inverse/radicals.tsv"
    rad={int(c,16):int(num) for c,num in (line.split() for line in table.read_text().splitlines())}
    exclude=prior(root)
    used={q["codepoint"] for path in exclude for q in read(path)["rows"]}
    train={q["radical"] for q in read(exclude[0])["rows"]}
    candidates=sorted(cp for cp,r in rad.items() if cp not in used and r not in train
                      and split(r)=="test" and 0x3400<=cp<=0x9fff)
    random.Random(SEED).shuffle(candidates)
    files={name:paths(root,name) for name in NAMES}
    controls={name:{w:ft.Face(str(f),index=0) for w,f in mapping.items()} for name,mapping in files.items()}
    for name,faces in controls.items():
        for w,f in faces.items():
            with TTFont(files[name][w],fontNumber=0,lazy=True) as obj:
                if (f.family_name.decode()!=NAMES[name] or obj["OS/2"].usWeightClass!=w):
                    raise ValueError("incorrect family or weight")
            set_origin(f,128)
    seen={key:set() for key in NAMES}
    for cohort in ("train","validation","test"):
        f=root/f"noto/{cohort}/src128.raw"
        if f.exists():
            seen["other-noto"].update(sha256(x).digest() for x in np.memmap(f,np.uint8,"r").reshape(-1,128,128))
    items=[]
    for cp in candidates:
        if any(not f.get_char_index(cp) for fs in controls.values() for f in fs.values()):
            continue
        masks={}
        for name,fs in controls.items():
            f=fs[400]
            try:
                tile=render(f,f.get_char_index(cp),128)
            except ValueError:
                break
            key=sha256(tile).hexdigest()
            if not tile.any() or bytes.fromhex(key) in seen[name]:
                break
            masks[name]=key
        if len(masks)!=len(NAMES):
            continue
        for name,key in masks.items():
            seen[name].add(bytes.fromhex(key))
        items.append(dict(id=f"U+{cp:04X}",codepoint=cp,radical=rad[cp],regular=masks))
        if len(items)==n:
            break
    print("distinct",len(items),len(set(row["radical"] for row in items)),flush=True)
    if len(items)!=n:
        raise ValueError("insufficient common coverage")
    for name in NAMES:
        directory=parent/name
        directory.mkdir(exist_ok=True,parents=True)
        out=directory/"selection.json"
        data=dict(family=name,weights=paths_digest(files[name]),rows=items,seed=SEED,
                  exclusions=[digest(f) for f in exclude],radicals=digest(table))
        if out.exists() and read(out)!=data:
            raise ValueError("changed selection")
        if not out.exists():
            save_json(out,data)


def locked(root,part):
    directory=root/FOLDER/"sets"/part
    doc=read(directory/"selection.json")
    files=paths(root,part)
    if (doc["family"]!=part or doc["exclusions"]!=[digest(f) for f in prior(root)] or
        doc["weights"]!=paths_digest(files) or doc["radicals"]!=digest(root.parent/"inverse/radicals.tsv")):
        raise ValueError("changed reference set")
    return directory,files,doc["rows"]


def images(file,rows,sizes):
    f=ft.Face(str(file),index=0)
    idx=[f.get_char_index(q["codepoint"]) for q in rows]
    data={}
    outside={}
    for s in sizes:
        set_origin(f,s)
        clips=[]
        data[s]=np.stack([render(f,k,s,clips) for k in idx])
        outside[s]=[i+1 for i,k in enumerate(idx) if k in clips]
    return data,outside


def traced(root,part):
    directory,files,rows=locked(root,part)
    file=directory/"regular.otf"
    meta=directory/"regular.json"
    settings={"order":digest(directory/"selection.json"),"source":digest(files[400]),"side":512,"params":PRECISE}
    if not file.exists():
        data,clips=images(files[400],rows,[512])
        tmp=file.with_suffix(".part")
        roundtrip(data[512],(),factor=1,workers=2,fractional=True,font_output=tmp,**PRECISE)
        tmp.replace(file)
        save_json(meta,dict(ink={str(k):v for k,v in clips.items()},config=settings,output=digest(file)))
    control=read(meta)
    if control["config"]!=settings or digest(file)!=control["output"]:
        raise ValueError("wrong traced font")
    return rows,file


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--count",type=int,default=N)
    p.add_argument("--trace",action="store_true")
    a=p.parse_args()
    select(a.root,a.count)
    if a.trace:
        for k in NAMES:
            rows,file=traced(a.root,k)
            print(k,len(rows),digest(file),flush=True)
