"""Reopen a compiled CFF2. Check unhinted outlines at named and intermediate positions."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from comparison import read
from metrics import save_json
from motion_cases import load_face
from motion_data import FOLDER
from motion_font import FAMILY
from motion_geometry import UPEM,ContourSet
from motion_source import geometry
from outline_health import valid
from outline import set_origin
from prepare import digest,render


def controls(root,label):
    folder=root/FOLDER/label
    file=folder/"MojiOutlineStudy-VF.otf"
    entry=read(folder/"font.json")
    if entry["font"]!=digest(file) or entry["recipe"]!=digest(folder/"index.json"):
        raise ValueError("unverified axis")
    reg,ids=geometry(root)
    if read(folder/"index.json")["ids"]!=ids:
        raise ValueError("wrong PUA order")
    with TTFont(file) as v:
        axes=[(x.axisTag,x.minValue,x.defaultValue,x.maxValue) for x in v["fvar"].axes]
        if (axes!=[("wght",300.,400.,700.)] or v["head"].unitsPerEm!=UPEM
            or v["name"].getDebugName(1)!=FAMILY or "CFF2" not in v
            or set(v.getBestCmap())!=set(range(0xf0000,0xf0000+len(ids)))
            or len(set(v.getBestCmap().values()))!=len(ids)
            or any(advance!=UPEM for advance,bearing in v["hmtx"].metrics.values())):
            raise ValueError("invalid font configuration")
    return file,reg,ids


def read_outline(face,gid):
    face.load_glyph(gid,ft.FT_LOAD_NO_SCALE|ft.FT_LOAD_NO_HINTING|ft.FT_LOAD_NO_BITMAP)
    g=face.glyph.outline
    return np.array(g.points,dtype=np.int64),np.asarray(g.tags,dtype=np.uint8)&3,tuple(g.contours)


def glyphs(case):
    file,reg,ids,start,weights,steps=case
    indices=range(start,start+len(ids))
    base,old=load_face(reg,indices)
    test,new=load_face(file,indices)
    results=[]
    for j,(key,a,b) in enumerate(zip(ids,old,new,strict=True)):
        points,tags,ends=read_outline(base,a)
        clips=np.cumsum(np.diff((-1,*ends)))[:-1]
        v=(points/[1.,-1.])*(1000/UPEM)+[0,880]
        data=ContourSet.read(list(zip(np.split(tags,clips),np.split(v,clips),strict=True)))
        if not np.array_equal(points,data.base):
            raise ValueError("altered contour coordinates")
        bad={}
        reduced=[]
        equal=[]
        for weight in weights:
            test.set_var_design_coords([weight])
            q,t,e=read_outline(test,b)
            local=data
            if e!=ends or not np.array_equal(t,tags):
                if weight==400 or len(e)!=len(ends):
                    raise ValueError((weight,key,"different regular or contours"))
                boundaries=(np.array(e)+1)[:-1]
                uv=q/[1.,-1.]*(1000/UPEM)+[0,880]
                local=ContourSet.read(list(zip(np.split(t,boundaries),np.split(uv,boundaries),strict=True)))
                reduced.append(weight)
            if np.array_equal(q,points):
                equal.append(weight)
            elif weight==400:
                raise ValueError((key,"regular differs"))
            evidence=local.health(q,steps)
            if not valid(evidence):
                bad[str(weight)]=evidence
        results.append(dict(i=start+j,id=key,same=equal,errors=bad,resegmented=reduced))
    return results


def outlines(root,label,workers,step,samples):
    file,regular,ids=controls(root,label)
    start=monotonic()
    weights=list(range(300,701,step))
    if 400 not in weights or 700 not in weights:
        raise ValueError("missing anchors")
    segments=64
    cases=[(file,regular,ids[j:j+segments],j,weights,samples) for j in range(0,len(ids),segments)]
    data=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for chunk in pool.map(glyphs,cases):
            data.extend(chunk)
            if len(data)%512==0:
                print(label,len(data),sum(bool(r["errors"]) for r in data),round(monotonic()-start,1),flush=True)
    if [r["id"] for r in data]!=ids:
        raise ValueError("letter order changed")
    bad=[r["id"] for r in data if r["errors"]]
    same=dict(Counter(w for r in data for w in r["same"]))
    print(label,"tested",len(data)*len(weights),"errors",len(bad),bad[:8],"same",same,flush=True)
    save_json(file.parent/f"outlines-{step}-{samples}.json",dict(source=digest(file),
        samples=samples,weights=weights,same=same,bad=bad,rows=data))


def images(root,label,sizes,*,kind="otf"):
    file,src,ids=controls(root,label)
    base,old=load_face(src,range(len(ids)))
    if kind=="woff2":
        import io
        buf=io.BytesIO()
        file=file.with_suffix(".woff2")
        with TTFont(file) as f:
            f.flavor=None
            f.save(buf)
        buf.seek(0)
        test=ft.Face(buf)
        new=[test.get_char_index(0xf0000+i) for i in range(len(ids))]
    else:
        test,new=load_face(file,range(len(ids)))
    weights=[300,350,400,450,500,550,600,650,700]
    report={}
    for size in sizes:
        set_origin(base,size)
        set_origin(test,size)
        old_images=np.stack([render(base,k,size,[]) for k in old])
        filled=[]
        stats={}
        for w in weights:
            test.set_var_design_coords([w])
            outside=[]
            x=np.stack([render(test,k,size,outside) for k in new])
            count=x.sum((1,2),dtype=np.int64)
            filled.append(count)
            different=(x!=old_images).any((1,2))
            stats[str(w)]={"empty":np.flatnonzero(count==0).tolist(),"outside":outside,
                "changed":int(np.count_nonzero(different)),"total":int(count.sum())}
            if w==400:
                stats["400"]["pixel_differences"]=np.flatnonzero(different).tolist()
        change=np.diff(np.stack(filled),axis=0)
        flat=np.flatnonzero((change==0).all(0)).tolist()
        failures=np.flatnonzero((change<0).any(0)).tolist()
        report[str(size)]=dict(weights=stats,unchanged=flat,nonmonotone=failures)
        print(label,kind,size,stats["400"]["changed"],"flat",len(flat),"lighter",len(failures),
              "bounds",sum(len(v["outside"]) for v in stats.values()),
              "empty",sum(len(v["empty"]) for v in stats.values()),flush=True)
    save_json(file.parent/f"images-{kind}.json",dict(file=digest(file),reference=digest(src),report=report))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label")
    p.add_argument("--images",choices=("otf","woff2"))
    p.add_argument("--step",type=int,default=25)
    p.add_argument("--samples",type=int,default=48)
    p.add_argument("--workers",type=int,default=2)
    p.add_argument("--sizes",nargs="+",type=int,default=[16,24,48,128,256])
    a=p.parse_args()
    if a.images:
        images(a.root,a.label,a.sizes,kind=a.images)
    else:
        outlines(a.root,a.label,a.workers,a.step,a.samples)
