"""Make a portable, offline inspection page for a variable-input GJ font."""
import argparse
import base64
import csv
import html
import json
from pathlib import Path

import numpy as np
from adaptive_proof import BASENAME,SIZES,START,paths
from comparison import read
from prepare import digest
from reference_fonts import embed
from report_detail import display_test


def data(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def numbers(value):
    return [int(v) for v in value.split()]


def build(root,budget,safe=False,clean=False,edge=False):
    folder,profile,out=paths(root,budget,safe,clean,edge)
    m=read(out/"manifest.json")
    old=root/"proof-peer1"
    notice=out/"SOURCE-LICENSE.txt"
    for key,path in (("font",out/f"{BASENAME}.otf"),("woff2",out/f"{BASENAME}.woff2"),
            ("older_font",old/f"{BASENAME}.otf"),("source_notice",notice),
            ("examples",out/"examples.npz"),("mapping",out/"mapping.csv"),("audit",folder/f"{profile}.json")):
        if digest(path)!=m[key]:
            raise ValueError(f"wrong {key}")
    if digest(old/f"{BASENAME}.otf")!=read(old/"manifest.json")["font"]:
        raise ValueError("previous font changed")
    with (out/"mapping.csv").open(encoding="utf-8",newline="") as f:
        table=list(csv.DictReader(f))
    if len(table)!=m["glyphs"]:
        raise ValueError("incomplete index")
    prior=read(root/"peer-request/gj/q000.json")
    current=read(folder/f"{profile}.json")
    entries=[]
    with np.load(out/"examples.npz",allow_pickle=False) as images:
        tiles={}
        for i,(v,a,b) in enumerate(zip(table,prior["rows"],current["rows"],strict=True)):
            if v["id"]!=a["id"].upper() or a["id"]!=b["id"] or int(v["local_pua"][2:],16)!=i+START:
                raise ValueError("glyph order changed")
            earlier=numbers(v["before_failed"])
            now=numbers(v["changed_sizes"])
            records=[]
            for s in sorted(set(earlier+now)):
                key=f"{i}_{s}"
                pixels=images[key]
                if pixels.shape!=(3,s,s) or pixels.dtype!=np.uint8:
                    raise ValueError("invalid atlas shape")
                tiles[key]=base64.b64encode(pixels.tobytes()).decode("ascii")
                x,z=a[str(s)],b[str(s)]
                delta=np.count_nonzero((pixels[1]>=128)!=(pixels[2]>=128))
                records.append({"px":s,"lost":x["lost"],"holes":x["holes_delta"],
                    "ink":x["components_delta"],"pass":not z["changed"],"delta":int(delta),
                    "before":round(x["iou"],6),"after":round(z["iou"],6)})
            entries.append({"index":i,"name":v["id"],"cursive":bool(int(v["cursive_candidate"])),
                "inputs":numbers(v["extra_px"]),"old":earlier,"fail":now,"sizes":records})
        if set(images.files)!=set(tiles):
            raise ValueError("unindexed example")
    css,terms=embed(root,m)
    if not css:
        raise ValueError("need the verified local comparison fonts")
    src=Path(__file__).parent
    shell=(src/"active_view.html").read_text()
    total=m["stats"]["n"]
    group=m["groups"]["all"]
    stability=display_test(out,m)
    verified=stability is not None and not stability["failures"]
    zoom="大きなサイズの描画確認は未完了です。"
    if verified:
        zoom=f'16〜2,048px の全整数サイズで描画エラーなし（{stability["count"]:,} 回）。形状の比較は上記5サイズに限ります。'
    elif stability:
        zoom=f'拡大描画で {len(stability["failures"])} 字にエラーがあります。'
    elif not (safe or clean or edge):
        zoom="拡大描画に不具合がある修正前の見本です。"
    code=(src/"active_model.mjs").read_text().replace("export ","")
    for k,value in {
        "OTF":'<a href="gj-local-preview.otf" download>試作 OTF</a>' if verified else "",
        "ZOOM":zoom,
        "MODEL":code,"CONTROLLER":(src/"active_controller.js").read_text(),"INDEX":json.dumps(entries,separators=(",",":")),"SAMPLES":json.dumps(tiles,separators=(",",":")),
        "NEW":data(out/f"{BASENAME}.woff2"),"OLD":data(old/f"{BASENAME}.otf"),
        "REFERENCE":css,"TERMS":html.escape(notice.read_text())+terms,"TOTAL":f"{total:,}",
        "PASSED":f'{group["after"]:,}',"PREVIOUS":f'{group["before"]:,}',"FIXED":f'{group["recovered"]:,}',
        "REGRESSED":f'{group["regressed"]:,}',"EXTRA":f'{sum(m["stats"]["requests"]):,}',
        "PERCENT":f'{100*m["stats"]["pixels"]/(total*512**2):.2f}',
        "SIZES":"・".join(map(str,SIZES)),
    }.items():
        token="@@"+k+"@@"
        if token not in shell:
            raise ValueError(f"missing marker {token}")
        shell=shell.replace(token,value)
    path=out/"index.html"
    temp=path.with_suffix(".tmp")
    temp.write_text(shell,encoding="utf-8")
    temp.replace(path)
    print(path,len(entries),len(tiles),path.stat().st_size,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("budget",type=int)
    state=p.add_mutually_exclusive_group()
    state.add_argument("--safe",action="store_true")
    state.add_argument("--clean",action="store_true")
    state.add_argument("--edge",action="store_true")
    args=p.parse_args()
    build(args.root,args.budget,args.safe,args.clean,args.edge)
