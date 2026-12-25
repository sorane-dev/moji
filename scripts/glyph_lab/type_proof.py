"""Make a local proof from the actual exported OTFs. Never touch a released font."""

import argparse
import base64
import json
from pathlib import Path
import freetype as ft
from comparison import read
from prepare import digest

PUA = 0xF0000
FACES = {"400":"文選明朝 標準", "300":"文選明朝 細字", "700":"文選明朝 太字", "gothic":"文選ゴシック"}
ORDER = ("gj007503","gj007027","gj006873","gj003951","gj007873","gj006876","gj006811","gj006894")


def outline(face, index):
    gid = face.get_char_index(PUA + index)
    if not gid:
        raise ValueError("missing proof character")
    face.load_glyph(gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    shape = face.glyph.outline
    return shape.points, shape.tags, shape.contours


def write(file, body):
    tmp = file.with_suffix(file.suffix + ".part")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(file)


def font_entry(root, path, token, *, original=False):
    if digest(path) != token:
        raise ValueError("stale type proof")
    short = "proof-" + token[:20] + ".js"
    out = root / "proof-fonts" / short
    out.parent.mkdir(parents=True, exist_ok=True)
    # JS data files allow an entirely offline FontFace preview via file://.
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    content = 'window.registerProof("' + token + '","' + data + '");\n'
    if not out.is_file() or out.read_text(encoding='ascii') != content:
        write(out, content)
    return dict(file=None if original else str(path.relative_to(root)), sha=token, js="proof-fonts/"+short)


def recovery(root, source, ids):
    """Add real fonts with their own independent code points and Chrome scores."""
    import csv
    from highres import ACGJM
    from fontTools.ttLib import TTFont

    ref = digest(ACGJM)
    with TTFont(ACGJM, lazy=True) as f:
        cmap = f.getBestCmap()
        cp = [int(row["codepoint"].removeprefix("U+"),16) for row in source["rows"]]
        if [cmap.get(c) for c in cp] != ids:
            raise ValueError("different source code points")
    reference = font_entry(root, ACGJM, ref, original=True)
    groups = {}
    protocols=set()
    for label in ("peer1", "pulse16"):
        directory=root/f"proof-{label}"
        tests=root/"type-tests"/"browser"
        report=(tests if (tests/"pulse16.json").is_file() else root/"browser")/(label+".json")
        if not report.exists():
            return dict(reference=reference,cp=cp)
        doc=read(directory/"manifest.json")
        audit=read(report)
        if (doc["glyphs"]!=len(ids) or doc["source_font_hash"]!=ref
            or audit["reference"]!=ref or digest(directory/"mapping.csv")!=doc["mapping"]
            or audit["sizes"]!=[24,48,128] or audit["results"]["passed"]!=sum(x["pass"] for x in audit["results"]["rows"])):
            raise ValueError("uncertified browser comparison")
        protocols.add((audit["protocol"],audit["browser"]))
        with (directory/"mapping.csv").open(encoding="utf-8",newline="") as f:
            mapping=list(csv.DictReader(f))
        if ([(x["id"].lower(),int(x["local_pua"].removeprefix("U+"),16)) for x in mapping]!=
            [(name, PUA+i) for i,name in enumerate(ids)] or
            [x["id"] for x in audit["results"]["rows"]]!=ids):
            raise ValueError("proof does not use this order")
        groups[label]=dict(font=font_entry(root,directory/"gj-local-preview.woff2",audit["font"]),
            passed=audit["results"]["passed"],
            misses=[[s for s in audit["sizes"] if row[str(s)]["changed"] or row[str(s)]["overflow"]]
                     for row in audit["results"]["rows"]])
        if sum(not x for x in groups[label]["misses"])!=groups[label]["passed"]:
            raise ValueError("different failure calculation")
    if len(protocols)!=1:
        raise ValueError("changed browser between attempts")
    one,many=(groups[k] for k in ("peer1","pulse16"))
    return dict(reference=reference,cp=cp,browser=next(iter(protocols))[1],
        exports=[dict(font=x["font"],passed=x["passed"]) for x in (one,many)],
        sample=[dict(i=i,id=key.upper(),miss=[one["misses"][i],many["misses"][i]])
                for i,key in enumerate(ids)])

def prepare(root, label):
    folder = root / "catalogue/complete" / label
    source = folder / "proposals.json"
    record = read(source)
    export = root / ("combined-" + label)
    draft = read(export / "draft.json")
    ids = record["ids"]
    if (digest(source) != draft["source"] or digest(export/"factor.json") != draft["evidence"]
        or [x["id"] for x in read(root/"gj/manifest.json")["rows"]] != ids
        or len(set(ids))!=len(ids)):
        raise ValueError("different draft or character order")
    items = {v["id"]:v for v in record["items"]}
    if any(ids[v['master']]!=v["id"] for v in items.values()):
        raise ValueError("mismatched PUA")
    faces = {}
    for k, title in FACES.items():
        current = folder / f"{k}-before.otf"
        revised = export / f"{k}-after.otf"
        before = font_entry(root, current, record["fonts"][k]["before"]["sha256"])
        after = font_entry(root, revised, draft["fonts"][k])
        if after["sha"]!=record["fonts"][k]["after"]["sha256"]:
            raise ValueError("unexpected visible change after factoring")
        a, b = ft.Face(str(current)), ft.Face(str(revised))
        changed = {key for i,key in enumerate(ids) if outline(a,i)!=outline(b,i)}
        if changed!=set(items):
            raise ValueError(f"unexpected changes in {k} {changed.symmetric_difference(items)}")
        faces[k] = dict(title=title,before=before,after=after)
    rows=[]
    for key in sorted(items, key=lambda key:(ORDER.index(key) if key in ORDER else len(ORDER),key)):
        item=items[key]
        rows.append(dict(id=key.upper(), i=item["master"], kind=item["kind"], caption=item["caption"],
                         old=item["prior"], new=item["new"], change=item["variation"]["legacy"]["p1_count"]))
    real=recovery(root,read(folder/"report.json"),ids)
    return dict(faces=faces, rows=rows, count=len(ids), counts=draft['counts'],real=real,label=label,
                variable=(root/"variable.html").is_file(),routes=(root/"paths.html").is_file(),warning=[draft[key]['all']['legacy']['p1_count'] for key in ('before','after')])


def screening(r):
    if "review" not in r:
        return {"kind":"pilot"}
    from band_guard import grades
    review=grades(r)
    if r["review"]!=review or r.get("approved"):
        raise ValueError("wrong screening status")
    kind=("strict" if review["strict"] else "common" if review["sample"] else
            "standard" if review["standard"] else "risk")
    details={}
    for tag,row in r["independent"].items():
        details[tag]={key:sorted(v) for key,v in row.items() if v and key not in ("different","deltas","restored")}
    return {"kind":kind,"methods":r["methods"],"warnings":details,
            "axis":review["axis"],"strictAxis":review["strict_axis"],"identity":review["identity"]}


def group_variant(root,base,label,experiment):
    import copy
    source=root/"bands"/experiment
    record=read(source/"export.json")
    if (digest(root/"catalogue/complete"/label/"proposals.json")!=record["base"]
        or record["glyphs"]!=base["count"]):
        raise ValueError("different transfer parent")
    d=copy.deepcopy(base)
    d["registered"]=True
    d["experiment"]=experiment
    alt="broad" if (root/"bands/broad/export.json").is_file() else "expanded"
    d["alternates"]=alt if (root/"bands"/alt/"export.json").is_file() else None
    lookup={v["id"]:chr(v["codepoint"]) for v in read(root/"train.json")}
    rows=[]
    for item in record["rows"]:
        q=item["query"]
        before=len(q["idx"])
        after=len(item["candidate"].split("$"))-len(item["original"].split("$"))+before
        area=(("左","右"),("上","下"))[q["axis"]][q["flip"]]+"部"
        rows.append(dict(i=item["i"],id=item["id"].upper(),**screening(item),
              caption=f"{area}　{q['idx'][0]+1}画目を変更" if before==after==1 else
                      f"{area}　{before}画 → {after}画",old=[item["original"]],new=item["candidate"],
              pen=q["idx"][0]+1,
              before=item["before"],after=item["after"],region=area,
              donor=lookup[item["donor"]],donorId=item["donor"].upper(),count=[before,after]))
    order=("strict","common","standard","risk","pilot")
    d["rows"]=sorted(rows,key=lambda v:order.index(v["kind"]))
    d["grades"]={k:sum(y["kind"]==k for y in rows) for k in order}
    if sum(d["grades"].values())!=len(rows) or not rows:
        raise ValueError("empty review group")
    for key,face in d["faces"].items():
        face["before"]=face["after"]
        face["after"]=font_entry(root,source/f"{key}.otf",record["fonts"][key]["sha"])
    return d


def build(root, label="reading", *, target="index.html",experiment=None):
    data=prepare(root,label)
    html=Path(__file__).with_suffix(".html").read_text(encoding='utf-8')
    raw=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<', r'\u003c')
    if html.count("@@TYPE@@")!=1:
        raise ValueError("missing template marker")
    if experiment is None and label=="reading":
        experiment=next((key for key in ("refined","survey","examined","registered") if (root/"bands"/key/"export.json").is_file()),None)
    data["entries"]=(root/"combined-reading-starts/draft.json").exists()
    data["joint"]=next((k for k in ("reading-refined","reading-parts") if
        (root/f"combined-{k}/draft.json").is_file()),None)
    data["pilot"]=(root/"bands/registered/export.json").exists()
    if experiment:
        data=group_variant(root,data,label,experiment)
        if target=="index.html":
            write(root/"edits.html",html.replace('@@TYPE@@',raw))
            if experiment!="registered" and data["pilot"]:
                pilot=group_variant(root,prepare(root,label),label,"registered")
                write(root/"pilot.html",html.replace('@@TYPE@@',json.dumps(pilot,ensure_ascii=False).replace("<",r"\u003c")))
            if data["alternates"] and experiment!=data["alternates"]:
                expanded=group_variant(root,prepare(root,label),label,data["alternates"])
                write(root/"trials.html",html.replace('@@TYPE@@',json.dumps(expanded,ensure_ascii=False).replace("<",r"\u003c")))
            if data["joint"]:
                combined=prepare(root,data["joint"])
                write(root/"joint.html",html.replace('@@TYPE@@',json.dumps(combined,ensure_ascii=False).replace("<",r"\u003c")))
            if data["entries"]:
                report=prepare(root,"reading-starts")
                write(root/"starts.html",html.replace('@@TYPE@@',json.dumps(report,ensure_ascii=False).replace("<",r"\u003c")))
        raw=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    write(root/target,html.replace('@@TYPE@@',raw))
    print("checked",len(data["rows"]),data["count"],list(data["faces"]),root/target,flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--label",default="reading")
    p.add_argument("--experiment")
    p.add_argument("--target",default="index.html")
    a=p.parse_args()
    build(a.root,a.label,experiment=a.experiment,target=a.target)
