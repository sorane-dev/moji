"""Compare the original catalogue, accepted-for-testing edits and direct CFFs.

The recovery sees the reference as images, so its similarity is not a
quality score for the Mincho type design. Each score is tied to the binary
served in the offline specimen, with matching PUA slots for all exports.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from browser_audit import SIZES,START,draw,master
from comparison import read
from highres import ACGJM
from metrics import save_json
from prepare import digest
from quality import compare
from type_proof import font_entry,prepare,write


def collect(root,label,export):
    src=read(root/"catalogue/complete"/label/"proposals.json")
    ids=src["ids"]
    plan=prepare(root,label)
    direct=root/("proof-"+export)
    data=read(direct/"manifest.json")
    if (data["glyphs"]!=len(ids) or data["source_font_hash"]!=digest(ACGJM)
        or data["mapping"]!=digest(direct/"mapping.csv")
        or read(root/"proof-pulse16/manifest.json")["mapping"]!=data["mapping"]):
        raise ValueError("unknown route mapping")
    path=direct/"gj-local-preview.woff2"
    f=font_entry(root,path,digest(path))
    return ids,plan,[plan["faces"]["400"][key] for key in ("before","after")]+[f]


def audit(root,label,export):
    ids,plan,fonts=collect(root,label,export)
    dest=root/"type-tests"/"routes"
    dest.mkdir(parents=True,exist_ok=True)
    exe=shutil.which("google-chrome") or shutil.which("chromium")
    if not exe:
        raise RuntimeError("need a browser")
    version=subprocess.check_output([exe,"--version"],text=True).strip()
    src,outside=draw(master(ids),len(ids),SIZES,exe)
    if any(outside.values()):
        raise ValueError("reference clipped")
    for f in fonts:
        spec=dict(reference=digest(ACGJM),manifest=digest(root/"gj/manifest.json"),
                 chrome=version,sizes=list(SIZES),sha=f["sha"],
                 code=digest(Path(__file__).with_name("browser_audit.py")))
        file=dest/(f["sha"]+".json")
        if file.exists():
            saved=read(file)
            if saved["spec"]!=spec:
                raise ValueError("stale route audit")
            res=saved["results"]
        else:
            tiles,clip=draw((root/f["file"]).read_bytes(),len(ids),SIZES,exe)
            res=compare(src,tiles,clip,ids)
            save_json(file,dict(spec=spec,results=res))
        if [q["id"] for q in res["rows"]]!=ids:
            raise ValueError("inconsistent glyph order")
        print(f["file"],res["passed"],[round(x["iou"],7) for x in res["sizes"].values()],flush=True)


def build(root,label,export):
    ids,plan,fonts=collect(root,label,export)
    data=[read(root/"type-tests/routes"/(f["sha"]+".json")) for f in fonts]
    conditions=[{k:v for k,v in x["spec"].items() if k!="sha"} for x in data]
    if (not all(v==conditions[0] for v in conditions) or
        conditions[0]["reference"]!=plan["real"]["reference"]["sha"] or
        conditions[0]["sizes"]!=list(SIZES)):
        raise ValueError("different comparison protocol")
    for doc,f in zip(data,fonts,strict=True):
        if doc["spec"]["sha"]!=f["sha"] or [q["id"] for q in doc["results"]["rows"]]!=ids:
            raise ValueError("different rendered outlines")
    changes={v["id"]:v for v in plan["rows"]}
    cases=[]
    for i,key in enumerate(ids):
        ident=key.upper()
        rec=changes.get(ident)
        obs=[v["results"]["rows"][i] for v in data]
        cases.append(dict(id=ident,i=i,kind=rec["kind"] if rec else "",
            detail=rec["caption"] if rec else "",score=[q["128"]["iou"] for q in obs],
            misses=[[s for s in SIZES if q[str(s)]["changed"] or q[str(s)]["overflow"]] for q in obs]))
    def rank(q):
        return (q["kind"]=="group",bool(q["kind"]),q["score"][1]-q["score"][0])
    result=dict(fonts=fonts+[plan["real"]["reference"]],cp=plan["real"]["cp"],
                rows=sorted(cases,key=rank,reverse=True),changed=len(changes),export=export,variable=(root/"variable.html").is_file(),
                means=[q["results"]["sizes"]["128"]["iou"] for q in data],
                count=[q["results"]["passed"] for q in data])
    template=Path(__file__).with_suffix(".html").read_text()
    shared=Path(__file__).with_name("type_proof.html").read_text()
    loader=shared[shared.index("const cache=new Map()"):shared.index("const categories=")]
    html=template.replace("@@LOADER@@",loader).replace("@@FONT@@",
        json.dumps(result,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c"))
    write(root/"paths.html",html)
    print("paths",result["changed"],result["means"],result["count"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label")
    p.add_argument("export",choices=("peer1","pulse16","vertex13","detail13"))
    p.add_argument("--audit",action="store_true")
    a=p.parse_args()
    if a.audit:
        audit(a.root,a.label,a.export)
    else:
        build(a.root,a.label,a.export)
