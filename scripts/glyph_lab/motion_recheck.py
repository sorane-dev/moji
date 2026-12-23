"""Recheck a repaired font against *actual FreeType outlines* from its parent.

Every position is reopened. Only byte-identical outlines may share a polygon
test, never inferred equivalence of two recipes or their predicted shifts.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from ctypes import sizeof, string_at
from pathlib import Path
from time import monotonic
import freetype as ft

from comparison import read
from metrics import save_json
from motion_cases import load_face
from motion_verify import controls,glyphs
from prepare import digest


def signature(face,gid):
    face.load_glyph(gid,ft.FT_LOAD_NO_SCALE|ft.FT_LOAD_NO_HINTING|ft.FT_LOAD_NO_BITMAP)
    outline=face.glyph.outline._FT_Outline
    if outline.n_contours<1 or outline.n_points<1:
        raise ValueError("missing variable glyph")
    return (string_at(outline.points,outline.n_points*sizeof(ft.FT_Vector)),
            string_at(outline.tags,outline.n_points),
            string_at(outline.contours,outline.n_contours*sizeof(outline.contours._type_)))


def compare(task):
    base,file,src,offset,ids,weights,samples=task
    indices=range(offset,offset+len(ids))
    a,old=load_face(base,indices)
    b,new=load_face(file,indices)
    changed=set()
    for w in weights:
        a.set_var_design_coords([w])
        b.set_var_design_coords([w])
        for i,(oa,nb) in enumerate(zip(old,new,strict=True)):
            if i not in changed and signature(a,oa)!=signature(b,nb):
                changed.add(i)
    return [glyphs((file,src,[ids[j]],offset+j,weights,samples))[0] for j in sorted(changed)]


def run(root,parent,label,step,samples,workers):
    start=monotonic()
    a,prior,refs=controls(root,parent)
    b,src,ids=controls(root,label)
    if src!=prior or refs!=ids:
        raise ValueError("different comparison set")
    name=f"outlines-{step}-{samples}.json"
    path=a.parent/name
    doc=read(path)
    weights=list(range(300,701,step))
    if (doc["source"]!=digest(a) or weights!=doc["weights"] or samples!=doc["samples"] or
        [r["id"] for r in doc["rows"]]!=ids or 400 not in weights or 700 not in weights):
        raise ValueError("incomplete parent data")
    cases=[(a,b,src,j,ids[j:j+64],weights,samples) for j in range(0,len(ids),64)]
    rows=doc["rows"]
    changes=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i,part in enumerate(pool.map(compare,cases),1):
            for r in part:
                if rows[r["i"]]["id"]!=r["id"]:
                    raise ValueError("mismatched comparison")
                changes.append(r["id"])
                rows[r["i"]]=r
            if i%8==0:
                print(label,64*i,len(changes),round(monotonic()-start,2),flush=True)
    same=dict(Counter(w for r in rows for w in r["same"]))
    bad=[r["id"] for r in rows if r["errors"]]
    print(label,"tested",len(ids)*len(weights),"recomputed",len(changes),"errors",bad[:12],"same",same,flush=True)
    save_json(b.parent/name,dict(source=digest(b),samples=samples,weights=weights,same=same,
              bad=bad,rows=rows,parent=doc["source"],screen=digest(path),recalculated=changes))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parent")
    p.add_argument("label")
    p.add_argument("--step",type=int,default=1)
    p.add_argument("--samples",type=int,default=40)
    p.add_argument("--workers",type=int,default=2)
    args=p.parse_args()
    run(args.root,args.parent,args.label,args.step,args.samples,args.workers)
