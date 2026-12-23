"""Control for transfer of a displacement predictor to traced (raster-only) inputs."""
import argparse
from pathlib import Path
from time import monotonic
import cv2
import freetype as ft
import numpy as np
from PIL import Image,ImageDraw,ImageFont

from comparison import read
from metrics import save_json
from motion_data import FOLDER,WEIGHTS
from motion_study import Batch,OPTIONS,PROFILES,predict
from motion_regularize import CONFIG,outlines
from outline import compile_otf,roundtrip
from prepare import digest,render
from outline import set_origin
from quality import compare
from study import PRECISE
from weight import actual_master,master_files

PICKS=("gj007130","gj006809","gj008818","gj007027","gj006929","gj006830",
       "gj007853","gj001476","gj006599","gj008547","gj007822","gj007003")
VIEW=(128,)
STAGES=(400,*WEIGHTS)


def traced(root,part):
    folder=root/FOLDER/"trace"
    folder.mkdir(exist_ok=True,parents=True)
    src=(root/"noto/interpolation/selection.json" if part=="reserve" else root/f"noto/{part}/manifest.json")
    rows=read(src)["rows"]
    file=folder/(part+".otf")
    master=master_files(root/"noto")[400]
    meta=dict(order=digest(src),source=digest(master),params=PRECISE,side=512)
    if not file.exists():
        tiles=actual_master(master,400,rows,[512])[0][512]
        tmp=file.with_suffix(".tmp")
        roundtrip(tiles,(),factor=1,workers=3,fractional=True,font_output=tmp,**PRECISE)
        tmp.replace(file)
        save_json(file.with_suffix(".json"),{"config":meta,"output":digest(file)})
    if read(file.with_suffix(".json"))!={"config":meta,"output":digest(file)}:
        raise ValueError("different traced input")
    return rows,file


def load_face(file,keys):
    f=ft.Face(str(file))
    idx=[f.get_char_index(0xf0000+j) for j in keys]
    if not all(idx):
        raise ValueError("invalid input slot")
    return f,idx


def show(file,rows,inks,*,side=142,extra=None):
    n=len(rows)
    width=side*len(inks)+94
    size=(width,side*n+27)
    page=Image.new("L",size,255)
    pen=ImageDraw.Draw(page)
    font=ImageFont.load_default(size=14)
    for i,key in enumerate(inks):
        pen.text((99+i*side,4),str(key),fill=22,font=font)
    for j,row in enumerate(rows):
        x,y=94,27+side*j
        pen.text((4,y+9),row["id"].upper(),fill=41,font=font)
        if extra:
            pen.text((4,y+34),extra[j],fill=55,font=font)
        for tiles in inks.values():
            page.paste(Image.fromarray(255-tiles[j]),(x,y))
            x+=side
    page.save(file)


def render_face(f,gids,size):
    set_origin(f,size)
    return np.stack([render(f,gid,size,[]) for gid in gids])


def trial(root,section,epoch,part,profiles,*,master="tuned16",n=0):
    cv2.setNumThreads(1)
    start=monotonic()
    folder=root/FOLDER/section
    weights=folder/f"epoch-{epoch:03}.bpk"
    out=folder/f"canonical-{part}-{epoch}-{n}"
    if part=="gj" and master!="tuned16":
        out=out/master
    out.mkdir(exist_ok=True,parents=True)
    if part=="gj":
        source=read(root/"gj/manifest.json")["rows"]
        indices={row["id"]:j for j,row in enumerate(source)}
        keys=[indices[x] for x in PICKS if x in indices]
        rows=[source[j] for j in keys]
        file=root/f"proof-{master}/gj-local-preview.otf"
    else:
        rows,file=traced(root,part)
        rows=rows[:n or None]
        keys=list(range(len(rows)))
    names=[q["id"] for q in rows]
    f,indices=load_face(file,keys)
    batch=Batch.from_faces(f,indices)
    print("sample",len(rows),len(batch.inputs),round(monotonic()-start,1),flush=True)
    delta=predict(batch.inputs,weights)
    ink=render_face(f,indices,128)
    refs={400:{128:ink}}
    settings=dict(source=digest(file),weights=digest(weights),ids=names)
    if part!="gj":
        fonts=master_files(root/"noto")
        refs={w:actual_master(fonts[w],w,rows,VIEW)[0] for w in STAGES}
    for profile in profiles:
        tiles={"Regular":ink}
        for j,w in enumerate(WEIGHTS):
            paths=(outlines(batch,delta[:,j,:],profile) if profile in CONFIG else
                   batch.paths(delta[:,j,:],profile))
            data,_,over=compile_otf(dict(paths=paths,side=1000),VIEW,font_args=OPTIONS)
            label=f"{w}-{profile}"
            res=compare(refs.get(w,refs[400]),data,over,names)
            metric=res["sizes"]["128"]
            ratio=data[128].sum()/ink.sum()
            print(label,"iou",round(metric["iou"],6),"pass",res["passed"],
                "lost",metric["lost"],"clip",metric["overflow"],"ink",round(ratio,3),
                round(monotonic()-start,1),flush=True)
            save_json(out/(label+".json"),dict(config=settings,result=res))
            tiles[str(w)]=data[128]
            if part!="gj":
                tiles["true "+str(w)]=refs[w][128]
        show(out/(profile+".png"),rows[:10],tiles,side=128)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("part",choices=("validation","test","gj"))
    p.add_argument("--profiles",nargs="+",choices=list(PROFILES)+list(CONFIG),default=["raw","firm","linked","smooth"])
    p.add_argument("--master",default="tuned16")
    p.add_argument("--limit",type=int,default=0)
    a=p.parse_args()
    trial(a.root,a.section,a.epoch,a.part,a.profiles,master=a.master,n=a.limit)
