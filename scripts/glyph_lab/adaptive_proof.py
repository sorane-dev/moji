"""Independently reopen a real per-glyph acquisition trial as OTF and WOFF2.

The extra views are not fixed across glyphs. Store a true row-level map and
check the priority order as well as every measured raster and unrequested
control. Keep earlier issues in a small, lossless three-way pixel archive.
"""
import argparse
import csv
import gzip
import json
import shutil
import tempfile
from pathlib import Path

import freetype as ft
import numpy as np
from adaptive import ranking
from comparison import read
from fidelity import Master
from fontTools.ttLib import TTFont
from fontTools.ttLib.woff2 import compress,decompress
from highres import ACGJM
from large_input import QUERY,SIDE
from metrics import save_json
from outline import set_origin
from peer_bridge import GROUP,LABEL,predict,policy
from prepare import digest,render
from proof import verify
from quality import metrics
from single_precision import render as draw

SIZES=(*QUERY,SIDE)
START=0xF0000
BASENAME="gj-local-preview"


def assignment(request,doc,n,q):
    order=np.asarray(request["rank"])
    if order.shape!=(n,len(QUERY)) or not np.array_equal(ranking(np.asarray(request["scores"])),order):
        raise ValueError("changed rank matrix")
    take=order<round(n*q/100)
    supplied={str(s):np.where(take[:,j])[0].tolist() for j,s in enumerate(QUERY)}
    if supplied!=doc["config"]["positions"] or doc["stats"]["requests"]!=[len(supplied[str(s)]) for s in QUERY]:
        raise ValueError("requested images and map disagree")
    return [tuple(s for s,mask in zip(QUERY,t,strict=True) if mask) for t in take]


def paths(root,budget,safe=False,clean=False,edge=False):
    prefix="edge" if edge else "clean" if clean else "safe" if safe else "q"
    label=f"{prefix}{budget:03}"
    key=f"{'bridge' if prefix=='q' else prefix}{budget}"
    return root/GROUP/"gj",label,root/f"proof-{key}"


def inspect(root,budget,safe=False,clean=False,edge=False):
    folder,key,out=paths(root,budget,safe,clean,edge)
    source=folder/f"{key}.json"
    doc=read(source)
    plan=read(folder/"requests.json")
    vectors=folder/f"{key}.json.gz"
    font=folder/f"{key}.otf"
    one=root/"proof-peer1"
    old=read(one/"manifest.json")
    previous=read(root/"peer-request/gj/q000.json")
    manifest=root/"gj/manifest.json"
    rows=read(manifest)["rows"]
    n=len(rows)
    token=policy(root)[1]
    teacher=Master(ACGJM,rows)
    estimates=np.array(plan["components"])
    if (n!=2709 or doc["stats"]["n"]!=n or doc["stats"]["five"]!=doc["passed"] or
        [r["id"] for r in doc["rows"]]!=teacher.ids or [r["id"] for r in previous["rows"]]!=teacher.ids or
        token!=doc["config"]["selection"] or plan["selection"]!=token or
        not np.array_equal(predict(root,estimates),np.asarray(plan["scores"])) or
        digest(folder/"requests.json")!=doc["config"]["request"] or
        digest(manifest)!=old["sources"] or digest(font)!=doc["font"] or digest(vectors)!=doc["paths"] or
        digest(ACGJM)!=old["source_font_hash"] or old["font"]!=digest(one/f"{BASENAME}.otf")):
        raise ValueError("inconsistent trial or source")
    supplied=assignment(plan,doc,n,budget)
    out.mkdir(exist_ok=True)
    with gzip.open(vectors,"rt") as f:
        batch=json.load(f)
    if len(batch["paths"])!=n:
        raise ValueError("wrong vector count")
    otf=out/f"{BASENAME}.otf"
    web=otf.with_suffix(".woff2")
    with tempfile.TemporaryDirectory(dir=out) as work:
        copy=Path(work)/otf.name
        images,nbytes,clip=draw(batch,"mj",SIZES,out=copy)
        if digest(copy)!=doc["font"] or doc["bytes"]!=nbytes or any(clip.values()):
            raise ValueError("recompiled OTF differs")
        verify(copy,n,images)
        print(key,"CFF verified",n,flush=True)
        compress(copy,web)
        check=Path(work)/"web.otf"
        decompress(web,check)
        verify(check,n,images)
        with TTFont(copy,checkChecksums=2) as a,TTFont(check,checkChecksums=2) as b:
            grid=a["head"].unitsPerEm
            if grid!=old["units_per_em"] or any(a.getTableData(t)!=b.getTableData(t) for t in ("CFF ","cmap","hmtx")):
                raise ValueError("changed font data under WOFF2")
        orig=ft.Face(str(one/f"{BASENAME}.otf"))
        actual=ft.Face(str(check))
        # Recheck glyph IDs, overflow and the exact structural metrics. The
        # roundtrip above also covers cmap and nonempty outlines.
        examples={}
        comparisons=0
        for s in SIZES:
            for face in (teacher.face,orig,actual):
                set_origin(face,s)
            failures=[]
            for i,(r,a,b) in enumerate(zip(rows,previous["rows"],doc["rows"],strict=True)):
                y=render(teacher.face,teacher.gids[i],s,failures)
                x=render(orig,orig.get_char_index(START+i),s,failures)
                z=images[s][i]
                if s==SIDE and not np.array_equal(render(actual,actual.get_char_index(START+i),s,failures),z):
                    raise ValueError("512px WOFF2 reconstruction mismatch")
                if any({**metrics(y,ink),"overflow":False}!=case[str(s)] for ink,case in ((x,a),(z,b))):
                    raise ValueError(f'unexpected measurement {r["id"]} {s}')
                if a[str(s)]["changed"] or b[str(s)]["changed"]:
                    examples[f"{i}_{s}"]=np.stack([y,x,z])
                comparisons+=1
            if failures:
                raise ValueError("overflow in paired audit")
            print(key,s,comparisons,"passed independent measurement",len(examples),flush=True)
        copy.replace(otf)
    archive=out/"examples.npz"
    np.savez_compressed(archive,**examples)
    mapping=out/"mapping.csv"
    edited=set(doc["corrected"])|set(doc["revised"])
    with mapping.open("w",encoding="utf-8",newline="") as f:
        table=csv.writer(f)
        table.writerow(["id","local_pua","cursive_candidate","extra_px","structure_match_all","changed_sizes","missing_sizes","local_edit","before_failed"])
        for i,(master,a,b) in enumerate(zip(rows,previous["rows"],doc["rows"],strict=True)):
            def marked(row,flag):
                return " ".join(str(s) for s in SIZES if row[str(s)][flag])
            failed=marked(b,"changed")
            if bool(failed)==bool(b["pass"]):
                raise ValueError("disagreement in pass status")
            table.writerow([master["id"].upper(),f"U+{START+i:05X}",int(master["cursive"]),
                " ".join(map(str,supplied[i])),int(b["pass"]),failed,marked(b,"lost"),int(i in edited),marked(a,"changed")])
    notice=ACGJM.with_name("LICENSE")
    shutil.copyfile(notice,out/"SOURCE-LICENSE.txt")
    partitions={}
    for name,group in (("all",None),("regular",False),("cursive",True)):
        idx=[i for i,r in enumerate(rows) if group is None or r["cursive"]==group]
        a=[previous["rows"][i]["pass"] for i in idx]
        b=[doc["rows"][i]["pass"] for i in idx]
        partitions[name]={"n":len(idx),"before":sum(a),"after":sum(b),
            "recovered":sum(y and not x for x,y in zip(a,b,strict=True)),
            "regressed":sum(x and not y for x,y in zip(a,b,strict=True))}
    save_json(out/"manifest.json",{"method":"ask-edge" if edge else "ask-clean" if clean else "ask-print" if safe else LABEL,"experiment":out.name.removeprefix("proof-"),"mode":"per-glyph","inputs":[SIDE],
        "extra_sizes":list(QUERY),"budget":budget,"profile":key,"stats":doc["stats"],"groups":partitions,
        "verified_sizes":list(SIZES),"glyphs":n,"units_per_em":grid,"sources":digest(manifest),
        "source_font":ACGJM.name,"source_font_hash":digest(ACGJM),"source_notice":digest(notice),
        "selection":token,"audit":digest(source),"font":digest(otf),"woff2":digest(web),
        "mapping":digest(mapping),"examples":digest(archive),"older_font":old["font"],
        "scope":"Local PUA for raster inspection only. No official mapping or public release."})
    print("verified",key,partitions,flush=True)


def stability(root,budget,safe=False,clean=False,edge=False):
    from press_study import SIZES as CHECKS,sweep
    source,key,out=paths(root,budget,safe,clean,edge)
    font=source/f"{key}.otf"
    n=2709
    mark=digest(font)
    results=sweep(str(font),n,root/"stability"/out.name.removeprefix("proof-"),mark)
    if digest(font)!=mark:
        raise ValueError("input font changed during verification")
    out.mkdir(exist_ok=True)
    save_json(out/"display.json",{"glyphs":n,"first":min(CHECKS),"last":max(CHECKS),"step":1,
        "library":list(ft.version()),"font":mark,"count":n*len(CHECKS),"failures":results})
    print(key,"checked",n*len(CHECKS),"failures",results,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("budget",type=int)
    p.add_argument("--stability",action="store_true")
    state=p.add_mutually_exclusive_group()
    state.add_argument("--safe",action="store_true")
    state.add_argument("--clean",action="store_true")
    state.add_argument("--edge",action="store_true")
    args=p.parse_args()
    (stability if args.stability else inspect)(args.root,args.budget,args.safe,args.clean,args.edge)
