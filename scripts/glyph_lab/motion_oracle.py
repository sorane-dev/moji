"""On training characters only, test whether the supervision survives tracing.

This reads target outlines and must never be treated as a predictive score.
"""
import argparse
from pathlib import Path
from collections import Counter
import tempfile
import numpy as np
from motion_adapt import adapt
from motion_cases import load_face
from motion_data import curves,WEIGHTS,FOLDER
from motion_font import build
from motion_geometry import ContourSet
from motion_project import scan,projected
from motion_select import native
from motion_study import canonical
from motion_teacher import masters,checked
from outline import set_origin
from prepare import render
from quality import SIZES,compare
from metrics import save_json
from weight import actual_master,master_files


def run(root,n):
    rows,source,vf=checked(root,n)
    fs=masters(vf)
    fonts=master_files(root/"noto")
    ids=[row["id"] for row in rows]
    with tempfile.TemporaryDirectory() as folder:
        f,gids=scan(fonts[400],[row["codepoint"] for row in rows],Path(folder)/"trace.otf")
        entries=[]
        errors=[]
        names=[]
        for row,i in zip(rows,gids,strict=True):
            loops=canonical(curves(f,i))
            _,_,delta,cost=projected(loops,fs,row["codepoint"])
            errors.append(cost)
            key,data,moves=adapt((row["id"],loops,delta))
            ls,_=native(loops,delta)
            entries.append((ContourSet.read(ls),moves))
            names.append(data["method"])
        print(n,len(np.concatenate(errors)),np.quantile(np.concatenate(errors),[.5,.9,.95,.99,1.]),
              Counter(names),flush=True)
        file=Path(folder)/"projected.otf"
        build(file,entries)
        ff,glyphs=load_face(file,range(len(rows)))
        data={}
        for w in (400,*WEIGHTS):
            ff.set_var_design_coords([w])
            over={s:[] for s in SIZES}
            x={}
            for s in SIZES:
                set_origin(ff,s)
                x[s]=np.stack([render(ff,g,s,over[s]) for g in glyphs])
            target,clip=actual_master(fonts[w],w,rows,SIZES)
            stats=compare(target,x,over,ids)
            print("training",n,w,stats["passed"],stats["sizes"]["128"]["iou"],flush=True)
            data[str(w)]=stats
    save_json(root/FOLDER/f"oracle-{n}.json",dict(scope="training",records=data))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--limit",default=80,type=int)
    a=p.parse_args()
    run(a.root,a.limit)
