"""Pair two compiled GJ trials, including every regression at its failing sizes."""
import argparse
import base64
import csv
import html
import json
import zlib
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM
from metrics import save_json
from outline import set_origin
from prepare import digest,render
from quality import metrics
from report_review import measured
from scale_collect import PANELS

CHOICES={"fixed":"固定","adaptive":"枚数を配分","pixels":"画素数を配分"}


def grouping(rows):
    stats=[]
    for title,sub in (("全体",rows),("一般字",[v for v in rows if not v["cursive"]]),
                      ("崩し字候補",[v for v in rows if v["cursive"]])):
        stats.append(dict(name=title,n=len(sub),before=sum(not v["old"] for v in sub),
                          after=sum(not v["fail"] for v in sub),
                          gains=sum(bool(v["old"]) and not v["fail"] for v in sub),
                          losses=sum(bool(v["fail"]) and not v["old"] for v in sub),
                          both=sum(bool(v["fail"]) and bool(v["old"]) for v in sub)))
    return stats


def index(root,manifest,refs):
    rows=manifest["rows"]
    if digest(ACGJM)!=manifest["sources"][str(ACGJM)]:
        raise ValueError("reference changed")
    output=[dict(index=i,name=v["id"].upper(),cursive=v["cursive"]) for i,v in enumerate(rows)]
    lookup={v["id"]:i for i,v in enumerate(rows)}
    if len(lookup)!=len(rows):
        raise ValueError("duplicate GJ name")
    for k,field,policy in zip(refs,("old","fail"),("fixed",refs[1]["policy"]),strict=True):
        file=root/k["report"]
        record=read(file)
        spec=record["config"]
        sizes=sorted(PANELS)
        if (spec["order"]!=digest(root/"gj/manifest.json") or k["policy"]!=policy or
            k["n"]!=len(rows) or sorted(map(int,record["failures"]))!=sizes):
            raise ValueError("unexpected trial")
        for v in output:
            v[field]=[]
            v[field+"_inputs"]=[]
        for s in sizes:
            for i in record["failures"][str(s)]:
                if not 0<=i<len(rows) or s in output[i][field]:
                    raise ValueError("unindexed failure")
                output[i][field].append(s)
        with file.with_name("requests.csv").open(encoding="utf-8",newline="") as stream:
            for q,row in enumerate(csv.DictReader(stream),1):
                s=int(row["size"])
                seen=output[lookup[row["glyph"]]][field+"_inputs"]
                if s not in spec["sizes"] or s in seen or int(row["request"])!=q:
                    raise ValueError("wrong image request")
                seen.append(s)
        if [sum(s in v[field+"_inputs"] for v in output) for s in spec["sizes"]]!=spec["counts"]:
            raise ValueError("inconsistent acquisition histogram")
    return output


def sample(item,faces,reference):
    i=item["index"]
    selected=sorted(set(item["old"]+item["fail"]))
    if 128 not in selected:
        selected.append(128)
    item["sizes"]=[]
    chunks={}
    for s in selected:
        set_origin(reference.face,s)
        tiles=[render(reference.face,reference.gids[i],s,[])]
        results=[]
        for field,face in zip(("old","fail"),faces,strict=True):
            set_origin(face,s)
            over=[]
            trial=render(face,face.get_char_index(0xf0000+i),s,over)
            result=metrics(tiles[0],trial)
            if bool(over or result["changed"])!=(s in item[field]):
                raise ValueError(f"raster mismatch at {i} / {s}")
            results.append(dict(lost=result["lost"],ink=result["components_delta"],
                 holes=result["holes_delta"],iou=result["iou"],bad=s in item[field],overflow=bool(over)))
            tiles.append(trial)
        bits=np.stack(tiles)
        item["sizes"].append(dict(px=s,scores=results,lost=any(x["lost"] for x in results),
                    delta=int(np.count_nonzero((bits[1]>=128)!=(bits[2]>=128)))))
        chunks[f"{i}_{s}"]=base64.b64encode(zlib.compress(bits.tobytes(),3)).decode("ascii")
    return chunks


def build(root,other="adaptive",budget=4):
    reports=measured(root)
    targets=[]
    for key in ("fixed",other):
        trial,=(k for k in reports if k["part"]=="gj" and k["budget"]==budget
             and k["limit"]==.003 and k["policy"]==key)
        targets.append(trial)
    manifest=read(root/"gj/manifest.json")
    entries=index(root,manifest,targets)
    stats=grouping(entries)
    teacher=Master(ACGJM,manifest["rows"])
    faces=[ft.Face(str((root/k["report"]).with_name("local.otf"))) for k in targets]
    rows=[v for v in entries if v["old"] or v["fail"]]
    chunks={}
    for v in rows:
        chunks.update(sample(v,faces,teacher))
    directory="panel-review" if other=="adaptive" and budget==4 else f"panel-review-{other}-{budget:g}"
    out=root/directory
    out.mkdir(exist_ok=True)
    ui=Path(__file__).with_suffix(".html")
    page=ui.read_text(encoding="utf-8")
    data={"groups":stats,"trials":targets,"rows":rows,"names":[CHOICES[t["policy"]] for t in targets]}
    for item,value in {"DATA":json.dumps(data,ensure_ascii=False,separators=(",",":")),
         "SAMPLES":json.dumps(chunks,separators=(",",":")),
         "CODE":ui.with_name("active_model.mjs").read_text().replace("export ",""),
         "TERMS":html.escape(ACGJM.with_name("LICENSE").read_text(encoding="utf-8"))}.items():
        page=page.replace(f"@@{item}@@",value)
    (out/"index.html").write_text(page,encoding="utf-8")
    save_json(out/"audit.json",{"groups":stats,"samples":len(chunks),
              "index":digest(out/"index.html"),"source":digest(root/"gj/manifest.json"),
              "exports":{k["report"]:digest(root/k["report"]) for k in targets}})
    print(directory,stats,len(chunks))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--other",choices=("pixels","adaptive"),default="adaptive")
    p.add_argument("--budget",type=float,default=4)
    a=p.parse_args()
    build(a.root,a.other,a.budget)
