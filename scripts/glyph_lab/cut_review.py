"""Make a self-contained microscope for comparing compiled trial fonts."""
import argparse
import base64
import csv
import json
from pathlib import Path

import freetype as ft
from comparison import read
from highres import ACGJM
from outline import set_origin
from prepare import digest,render
from quality import metrics
from scale_collect import PANELS


def specimen(root,label,name):
    if label=="source":
        face=ft.Face(str(ACGJM))
        gid=face.get_name_index(name.lower().encode("ascii"))
        if not gid:
            raise ValueError("reference glyph missing")
        return face,gid,None
    folder=root/f"proof-{label}"
    sheet=folder/"mapping.csv"
    archive=folder/"gj-local-preview.otf"
    doc=read(folder/"manifest.json")
    if (digest(archive)!=doc["font"] or digest(ACGJM)!=doc["source_font_hash"]
        or digest(sheet)!=doc["mapping"] or doc["verified_sizes"]!=sorted(PANELS)):
        raise ValueError("unverified comparison")
    with sheet.open(encoding="utf-8",newline="") as f:
        (row,)=(r for r in csv.DictReader(f) if r["id"]==name)
    face=ft.Face(str(archive))
    gid=face.get_char_index(int(row["local_pua"].removeprefix("U+"),16))
    if not gid:
        raise ValueError("trial glyph missing")
    changed=set(map(int,row["changed_sizes"].split()))
    return face,gid,changed


def compare(root,labels,name):
    docs=[specimen(root,key,name) for key in labels]
    if labels[0]!="source":
        raise ValueError("expected reference first")
    data={}
    for s in sorted(PANELS):
        tiles=[]
        source=None
        for face,gid,failures in docs:
            set_origin(face,s)
            ink=render(face,gid,s)
            if source is None:
                source=ink
            record=metrics(source,ink)
            if failures is not None and record["changed"]!=(s in failures):
                raise ValueError("re-rendered OTF differs from published proof")
            tiles.append({"stats":record,"ink":base64.b64encode(ink.tobytes()).decode("ascii")})
        data[s]=tiles
    return data


def build(root):
    name="GJ007638"
    table=compare(root,("source","solid13","optical13"),name)
    out=root/"optical-review"
    out.mkdir(exist_ok=True)
    raw=Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    page=raw.replace("@@DATA@@",json.dumps(table,separators=(",",":")))
    (out/"index.html").write_text(page,encoding="utf-8")
    for s,tiles in table.items():
        print(s,[round(t["stats"]["iou"],7) for t in tiles],[t["stats"]["changed"] for t in tiles])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    build(p.parse_args().root)
