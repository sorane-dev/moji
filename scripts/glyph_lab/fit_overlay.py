"""Stage only a verified GJ supplement. Leave the original KAGE tiles intact."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil

from fontTools.ttLib import TTFont

from comparison import read
from fit_fonts import VF, STATIC, MATCH
from prepare import digest
from type_proof import write


def stage(data,proof,result,previous=None):
    ver=read(proof/"font-check.json")
    if ver["index"]!=digest(data/"index.tsv"):
        raise ValueError("different KAGE index")
    for name,token in ver["files"].items():
        if digest(proof/name)!=token:
            raise ValueError(f"changed {name}")
    meta=read(data/"meta.json")
    tables=read(result/"fit.json")
    if meta["style"]!="mincho" or any(tables[k]!=meta["sprite"][k] for k in ("tile_size","cols","pairs_per_sheet")):
        raise ValueError("incompatible sprite geometry")
    with (data/"index.tsv").open() as file:
        prior={int(x["gid"]):x for x in csv.DictReader(file,delimiter="\t") if x["src"]=="1"
               and meta["dicts"]["match_kinds"][int(x["mk"])] in MATCH}
    cases=tables["rows"]
    if (len(prior)!=ver["count"] or len(cases)!=len(prior)
        or {v["gid"] for v in cases}!=set(prior) or len(cases)==0):
        raise ValueError("incomplete audit supplement")
    for v in cases:
        row=prior[v["gid"]]
        if (v["cp"]!=row["cp"] or v["id"]!=(row["ref_diff"] or row["kage"])
            or not 0<=v["fit"]["iou"]<=1):
            raise ValueError("GJ audit mapping mismatch")
        v["prior"]=float(row["iou"])
    points={int(v["cp"][2:],16) for v in cases}
    if len(points)!=len(prior):
        raise ValueError("duplicate code point")
    inputs={"new.woff2":proof/(VF+".woff2"),"reference.woff2":proof/"acgjm.woff2",
            "OFL.txt":proof/"OFL.txt","NotoSerif-LICENSE.txt":proof/"NotoSerif-LICENSE.txt",
            "mapping.csv":proof/"mapping.csv"}
    if previous:
        inputs["release.woff2"]=previous
        inputs["Bunsen-OFL.txt"]=Path(__file__).resolve().parents[2]/"OFL.txt"
    for k,f in inputs.items():
        if k.endswith(".woff2"):
            with TTFont(f,lazy=True) as font:
                if (not points.issubset(font.getBestCmap()) or
                    k=="new.woff2" and points!=set(font.getBestCmap()) or
                    k!="reference.woff2" and not any(a.axisTag=="wght" and
                        (a.minValue,a.defaultValue,a.maxValue)==(300,400,700) for a in font["fvar"].axes)):
                    raise ValueError(f"wrong preview font {k}")
    n=tables["pairs_per_sheet"]
    if tables.get("small_tile_size")!=24:
        raise ValueError("missing 24px audit")
    for i in range((len(cases)+n-1)//n):
        for prefix in ("s","s24_"):
            name=f"{prefix}{i:04}.png"
            inputs[name]=result/name
    stats=dict(count=len(cases),before=sum(v["prior"] for v in cases)/len(cases),
               after=sum(v["fit"]["iou"] for v in cases)/len(cases),
               better=sum(v["fit"]["iou"]>v["prior"] for v in cases),
               counter={str(s):sum(v["fit"][f"counters_gen_{s}"]!=v["fit"][f"counters_ref_{s}"]
                   for v in cases) for s in (24,128)})
    notice=("文選明朝 GJ 試作 / Local fit-gap review\n"
        "新しい字形は追加文字行政事務標準明朝（2026-08-18）の画像を基に復元しました。\n"
        "太さは Noto Serif CJK JP を使って学習したモデルで推定しています。\n"
        "デジタル庁の著作権表示と予約フォント名の指定は OFL.txt を参照してください。\n"
        "Noto Serif CJK JP © 2017–2024 Adobe. NotoSerif-LICENSE.txt\n"
        "比較用の文選明朝は既存の KAGE 定義から描画したものです。\n")
    if previous:
        notice+="配布版の比較には Bunsen Mincho GJ v0.9.0 を使います。Bunsen-OFL.txt\n"
    tables.update(stats=stats,files={k:digest(f) for k,f in inputs.items()},
                  previous=bool(previous),index=ver["index"],font=ver["files"][STATIC+".otf"])
    text=json.dumps(tables,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    version=sha256((text+notice).encode()).hexdigest()[:16]
    out=data/("gj-"+version)
    out.mkdir(exist_ok=True)
    for name,source in inputs.items():
        shutil.copyfile(source,out/name)
    write(out/"NOTICE.txt",notice)
    write(out/"fit.json",text)
    meta["gj_proof"]=dict(version=version,count=len(cases))
    write(data/"meta.json",json.dumps(meta,ensure_ascii=False,separators=(",",":")))
    print(version,stats,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("data",type=Path)
    p.add_argument("proof",type=Path)
    p.add_argument("result",type=Path)
    p.add_argument("--previous",type=Path)
    a=p.parse_args()
    stage(a.data,a.proof,a.result,a.previous)
