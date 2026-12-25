"""Read back the remapped OTF and WOFF2 files with FreeType at all integer weights."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from ctypes import sizeof, string_at
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from fontTools.ttLib.woff2 import decompress
import freetype as ft


def signature(face, gid):
    face.load_glyph(gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    outline=face.glyph.outline._FT_Outline
    if outline.n_contours<1 or outline.n_points<1:
        raise ValueError("empty outline")
    return (face.glyph.advance.x, string_at(outline.points, outline.n_points*sizeof(ft.FT_Vector)),
            string_at(outline.tags,outline.n_points),
            string_at(outline.contours,outline.n_contours*sizeof(outline.contours._type_)))


def as_face(p):
    if p.suffix==".woff2":
        out=BytesIO()
        decompress(p,out)
        out.seek(0)
        return ft.Face(out)
    return ft.Face(str(p))


def compare(item):
    files,rows,weights=item
    original,vf,web=map(as_face,files[:3])
    regular,regular_web=map(as_face,files[3:])
    if len(set(f.units_per_EM for f in (original,vf,web,regular,regular_web)))!=1:
        raise ValueError("EM mismatch")
    pairs=[]
    for name,slot,cp in rows:
        src=original.get_char_index(slot)
        i,j=vf.get_char_index(cp),web.get_char_index(cp)
        if not (src and i and j):
            raise ValueError("missing glyph "+name)
        pairs.append((name,src,i,j))
        if 400 in weights:
            a=signature(regular,regular.get_char_index(cp))
            b=signature(regular_web,regular_web.get_char_index(cp))
            if a!=b or a!=signature(vf,i):
                raise ValueError("regular differs "+name)
    for w in weights:
        for f in (original,vf,web):
            f.set_var_design_coords([w])
        for name,src,i,j in pairs:
            a=signature(original,src)
            if a!=signature(vf,i) or a!=signature(web,j):
                raise ValueError(f"{name}, {w} differs from verified master")
    return len(pairs)*len(weights)


def verify(source,proof,workers,out):
    files=[source/"MojiOutlineStudy-VF.otf"]+[proof/("BunsenMincho-GJ-Proof"+k) for k in ("-VF.otf","-VF.woff2",".otf",".woff2")]
    checks=json.loads((source/"outlines-1-40.json").read_text())
    sha={f.name:sha256(f.read_bytes()).hexdigest() for f in files}
    if checks["source"]!=sha[files[0].name] or checks["bad"] or checks["weights"]!=list(range(300,701)):
        raise ValueError("source axis has not passed geometry validation")
    slots={row["id"].upper():0xf0000+i for i,row in enumerate(checks["rows"])}
    with (proof/"mapping.csv").open() as f:
        rows=[(r["GJ"],slots[r["GJ"]],int(r["Unicode"][2:],16)) for r in csv.DictReader(f)]
    if len(set(row[1] for row in rows))!=len(rows) or len(set(row[2] for row in rows))!=len(rows):
        raise ValueError("duplicate glyph")
    tasks=[(files,rows,list(range(300+i,701,workers))) for i in range(workers)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        total=sum(pool.map(compare,tasks))
    info=dict(sha256=sha,glyphs=len(rows),variable_positions=total,axis=[300,400,700],outlines_match=True)
    out.write_text(json.dumps(info,indent=2)+"\n")
    print(total,"verified variable glyph positions, static 400 and web fonts match",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("proof",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=3,choices=range(1,33))
    a=p.parse_args()
    verify(a.source,a.proof,a.workers,a.output)
