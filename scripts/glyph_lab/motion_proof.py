"""Create an offline specimen and a local ZIP only after checking its actual fonts."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from comparison import read
from motion_browser import sources, loader, SIZES, TEST
from motion_cases import PICKS
from motion_font import NOTICES, FAMILY
from motion_source import SOURCE
from motion_verify import controls
from prepare import digest
from type_proof import PUA, prepare, write


def archive(directory, files):
    dest=directory/"MojiOutlineStudy.zip"
    tmp=dest.with_suffix(".part")
    with ZipFile(tmp,"w") as out:
        for file in files:
            info=ZipInfo("MojiOutlineStudy/"+file.name,(2026,12,23,0,0,0))
            info.external_attr=0o100644<<16
            out.writestr(info,file.read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=4)
    with ZipFile(tmp) as z:
        if len(z.namelist())!=len(files) or z.testzip():
            raise ValueError("failed to read the archive")
    tmp.replace(dest)
    return dest


def pack(file,ids):
    directory=file.parent
    woff=file.with_suffix(".woff2")
    ac=directory/"ACGJMincho-LICENSE.txt"
    noto=directory/"NotoSerif-LICENSE.txt"
    for x,y in zip(NOTICES,(ac,noto),strict=True):
        write(y,x.read_text(encoding="utf-8"))
    mapping=directory/"mapping.csv"
    write(mapping,"GJ,local_pua\n"+"".join(f"{key.upper()},U+{PUA+i:05X}\n" for i,key in enumerate(ids)))
    info=directory/"README.txt"
    write(info,f"""{FAMILY} / ローカル試作
{len(ids):,} 字。GJ 番号と試作用符号位置は mapping.csv に記録しています。
補助私用領域 U+{PUA:05X}〜U+{PUA+len(ids)-1:05X} を使います。一般の Unicode 文書には使えません。
通常のテキストに埋め込んだり、原資料や文選の公式版として扱ったりしないでください。

ACGJMincho の各文字を 13 サイズの画像にして標準の輪郭を復元しました。
Noto Serif CJK JP の太さの違いから学習したモデルで、輪郭の移動量を推定しました。
OpenType CFF2 の wght 軸は 300〜700、既定値は 400 です。Web 用 WOFF2 も同じ内容です。
標準以外に GJ の正解マスターはなく、特に細い隙間や線端の品質は未保証です。
参照資料の著作権表示と利用条件は同梱のライセンス文書を参照してください。

{digest(file)}  {file.name}
{digest(woff)}  {woff.name}
{digest(mapping)}  {mapping.name}
""")
    return archive(directory,[info,ac,noto,mapping,file,woff])


def verified(root,label):
    file,regular,ids=controls(root,label)
    folder=file.parent
    config=sources(root,label)
    report=read(folder/"chrome.json")
    if report["source"]!=dict(**config,sizes=list(SIZES),weights=list(TEST)):
        raise ValueError("browser check belongs to a different variable font")
    for kind in ("otf","woff2"):
        img=read(folder/f"images-{kind}.json")
        if img["file"]!=digest(file.with_suffix("."+kind)) or img["reference"]!=digest(regular):
            raise ValueError("incorrect image report")
        if set(img["report"])!={"16","24","48","128","256"}:
            raise ValueError("missing pixel size")
        for audit in img["report"].values():
            if (audit["nonmonotone"] or audit["unchanged"] or audit["weights"]["400"]["changed"]
                or set(map(int,audit["weights"]))!=set(TEST)
                or any(q["empty"] or q["outside"] for q in audit["weights"].values())):
                raise ValueError("check exported font")
    drops={i:[] for i in range(len(ids))}
    for size in SIZES:
        audit=report["report"][str(size)]
        if any(audit[k] for k in ("diff","same","over","blank")):
            raise ValueError("browser font failure")
        for i,w,units in audit["drop"]:
            drops[i].append([size,w,units])
    inspected=[]
    for path in sorted(folder.glob("outlines-*.json")):
        data=read(path)
        if (data["source"]!=digest(file) or data["bad"] or
            data["same"].get("400")!=len(ids) or [v["id"] for v in data["rows"]]!=ids):
            raise ValueError(f"outline check failed {path.name}")
        inspected.extend(data["weights"])
    if not set(TEST)<=set(inspected):
        raise ValueError("missing outline check")
    return file,ids,config,drops,len(set(inspected))


def make(root,label,reference):
    file,ids,d,drops,tested=verified(root,label)
    original=prepare(root,reference)
    if original["count"]!=len(ids) or ids!=[r["id"] for r in read(root/"gj/manifest.json")["rows"]]:
        raise ValueError("wrong text order")
    examples={key:i for i,key in enumerate(PICKS)}
    findings=read(root/"browser"/(SOURCE+".json"))["results"]["rows"]
    records=read(file.parent/"index.json")["records"]
    if ids!=[v["id"] for v in records] or ids!=[v["id"] for v in findings]:
        raise ValueError("wrong diagnostic order")
    items=sorted([dict(i=i,id=key.upper(),c=original["real"]["cp"][i],drops=drops[i],
        scale=records[i]["amount"],issue=[[size,findings[i][str(size)]["components_delta"],findings[i][str(size)]["holes_delta"]]
        for size in SIZES if findings[i][str(size)]["changed"] or findings[i][str(size)]["overflow"]]) for i,key in enumerate(ids)],
        key=lambda x:examples.get(x["id"].lower(),len(ids)))
    d.update(rows=items,origin=original["real"]["reference"],
        old={k:original["faces"][k]["before"] for k in ("300","400","700")},
        routes=original["routes"],tested=tested,
        archive=str(pack(file,ids).relative_to(root)))
    return d


def build(root,label,reference="reading-refined"):
    data=make(root,label,reference)
    html=Path(__file__).with_suffix(".html").read_text()
    encoded=json.dumps(data,separators=(",",":"),ensure_ascii=False).replace("<",r"\u003c")
    write(root/"variable.html",html.replace("@@DATA@@",encoded).replace("@@LOADER@@",loader()))
    print(label,len(data["rows"]),"weights checked",data["tested"],data["archive"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label")
    p.add_argument("--reference",default="reading-refined")
    a=p.parse_args()
    build(a.root,a.label,a.reference)
