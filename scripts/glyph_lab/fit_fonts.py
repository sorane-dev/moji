"""Bind a checked image-recovery proof to the actual acgjm repertoire in an audit."""
import argparse
import csv
from pathlib import Path
from fontTools.ttLib.woff2 import compress
from zipfile import ZipFile

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
import freetype as ft

from comparison import read
from metrics import save_json
from prepare import SOURCES, digest

MATCH={"ai_jgj_high","ai_jgj_review"}
VF="BunsenMincho-GJ-Proof-VF"
STATIC="BunsenMincho-GJ-Proof"
AC_SHA="8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85"


def targets(data,reference,proof,expected):
    meta=read(data/"meta.json")
    if meta["style"]!="mincho" or len(set(proof))!=len(proof):
        raise ValueError("expected distinct Mincho glyphs")
    index={name:0xf0000+i for i,name in enumerate(proof)}
    mapping={}
    with TTFont(reference,lazy=True) as ac,(data/"index.tsv").open() as f:
        cmap=ac.getBestCmap()
        for row in csv.DictReader(f,delimiter="\t"):
            if row["src"]!="1" or meta["dicts"]["match_kinds"][int(row["mk"])] not in MATCH:
                continue
            cp=int(row["cp"].removeprefix("U+"),16)
            name=row["ref_diff"] or row["kage"]
            if (name not in index or cmap.get(cp)!=name or ac.getGlyphID(name)!=int(row["gid"])
                    or cp in mapping or not 0x100000<=cp<=0x10fffd):
                raise ValueError(f"different acgjm mapping {name} {cp}")
            mapping[cp]=dict(id=name,gid=int(row["gid"]),slot=index[name],kage=row["kage"])
    if (len(mapping)!=expected or len(mapping)!=meta["histograms"]["acgjm_ai"]["count"]
            or len({v["slot"] for v in mapping.values()})!=len(mapping)):
        raise ValueError("incomplete target population")
    return dict(sorted(mapping.items()))


def compare(src,dest,mapping,variable):
    a,b=(ft.Face(str(f)) for f in (src,dest))
    ids=[(a.get_char_index(v["slot"]),b.get_char_index(cp)) for cp,v in mapping.items()]
    if not all(x and y for x,y in ids) or len(ids)+1!=b.num_glyphs:
        raise ValueError("bad proof cmap")
    def get(face,i):
        face.load_glyph(i,ft.FT_LOAD_NO_SCALE|ft.FT_LOAD_NO_HINTING|ft.FT_LOAD_NO_BITMAP)
        g=face.glyph.outline
        return face.glyph.advance.x,g.points,g.tags,g.contours
    for w in (300,350,400,450,500,550,600,650,700) if variable else (400,):
        if variable:
            for font in (a,b):
                font.set_var_design_coords([w])
        for j,(i,k) in enumerate(ids):
            if get(a,i)!=get(b,k):
                raise ValueError(f"changed outline {j} at {w}")
    print("checked",dest.name,len(ids),flush=True)


def encode(source,output,mapping,license_text,*,variable):
    print("subsetting",source,flush=True)
    family="Bunsen Mincho GJ Proof"
    psname="BunsenMinchoGJProof"
    options=subset.Options()
    options.name_IDs=["*"]
    options.name_languages=["*"]
    options.notdef_outline=True
    options.hinting=True
    options.canonical_order=True
    options.recalc_timestamp=False
    with TTFont(source,recalcTimestamp=False,recalcBBoxes=False) as font:
        original=font.getBestCmap()
        cmap={cp:original[v["slot"]] for cp,v in mapping.items()}
        sub=subset.Subsetter(options=options)
        sub.populate(unicodes=[v["slot"] for v in mapping.values()])
        sub.subset(font)
        # Replace both Unicode encodings. Never retain a local study slot.
        font["cmap"].tables=[]
        for plat,enc in [(0,4),(3,10)]:
            table=CmapSubtable.newSubtable(12)
            table.platformID,table.platEncID,table.language=plat,enc,0
            table.cmap=cmap.copy()
            font["cmap"].tables.append(table)
        naming=font["name"]
        naming.names=[rec for rec in naming.names if rec.nameID>=256]
        for rec in naming.names:
            if "MojiOutlineStudy" in rec.toUnicode():
                rec.string=rec.toUnicode().replace("MojiOutlineStudy",psname)
        names={0:"Copyright (c) 2026 moji contributors. "+license_text.splitlines()[0],
               1:family,2:"Regular",3:"0.901;MOJI;"+psname+("-VF" if variable else "-Regular"),
               4:family+" Regular",5:"Version 0.901",6:psname+"-Regular",8:"moji project",
               10:"Local fit/gap review of GJ outlines reconstructed from acgjm images.",
               13:license_text,14:"https://openfontlicense.org"}
        if variable:
            names[25]=psname
        for k,name in names.items():
            naming.setName(name,k,3,1,0x409)
        for k,name in ((1,"文選明朝 GJ 試作"),(2,"Regular"),(4,"文選明朝 GJ 試作 Regular")):
            naming.setName(name,k,3,1,0x411)
        if not variable:
            cff=font["CFF "].cff
            top=cff.topDictIndex[0]
            cff.fontNames[0]=names[6]
            top.FamilyName=family
            top.FullName=names[4]
            top.version="0.901"
            for fd in top.FDArray:
                fd.FontName=psname+"-Regular-FD"
        font["OS/2"].recalcUnicodeRanges(font)
        font["OS/2"].usFirstCharIndex=font["OS/2"].usLastCharIndex=0xffff
        font["head"].fontRevision=.901
        font["head"].created=font["head"].modified=3849120000
        font.save(output)
    with TTFont(output,lazy=True) as f:
        if set(f.getBestCmap())!=set(mapping) or ("CFF2" in f)!=variable:
            raise ValueError("incorrect remapping")
    print("mapped",output,len(mapping),flush=True)
    compare(source,output,mapping,variable)
    compress(output,output.with_suffix(".woff2"))


def run(root,audit,archive,output,label,count):
    output.mkdir(exist_ok=True,parents=True)
    with ZipFile(archive) as z:
        for name in ("acgjm.ttf","OFL.txt","acgjm.woff2"):
            entry,=[v for v in z.namelist() if Path(v).name==name]
            (output/name).write_bytes(z.read(entry))
    reference=output/"acgjm.ttf"
    if digest(reference)!=AC_SHA:
        raise ValueError("wrong edition of acgjm")
    vf_dir=root/"motion"/label
    variable=vf_dir/"MojiOutlineStudy-VF.otf"
    base=root/"proof-vertex13"
    static=base/"gj-local-preview.otf"
    doc=read(vf_dir/"font.json")
    static_doc=read(base/"manifest.json")
    if (doc["font"]!=digest(variable) or doc["recipe"]!=digest(vf_dir/"index.json")
        or static_doc["font"]!=digest(static) or static_doc["source_font_hash"]!=AC_SHA):
        raise ValueError("unverified source")
    ids=read(vf_dir/"index.json")["ids"]
    with (base/"mapping.csv").open(encoding="utf8") as f:
        order=[(a["id"].lower(),a["local_pua"]) for a in csv.DictReader(f)]
        if order!=[(key,f"U+{0xf0000+i:05X}") for i,key in enumerate(ids)]:
            raise ValueError("different preview order")
    for spec in ("1-40","5-128","25-1024"):
        checks=read(vf_dir/("outlines-"+spec+".json"))
        if (checks["source"]!=doc["font"] or checks["bad"] or
            [a["id"] for a in checks["rows"]]!=ids):
            raise ValueError("missing curve checks")
    mapping=targets(audit,reference,ids,count)
    skipped=sorted(set(ids)-{v["id"] for v in mapping.values()})
    print("held out",skipped,flush=True)
    with (output/"mapping.csv").open("w",newline="") as f:
        rows=csv.writer(f)
        rows.writerow(["GJ","Unicode","ReferenceGID","KAGE"])
        for cp,row in mapping.items():
            rows.writerow([row["id"].upper(),f"U+{cp:06X}",row["gid"],row["kage"]])
    notice=(output/"OFL.txt").read_text(encoding="utf8")
    (output/"NotoSerif-LICENSE.txt").write_bytes((SOURCES/"fonts/NotoSerif-LICENSE").read_bytes())
    for src,name in ((static,STATIC),(variable,VF)):
        encode(src,output/(name+".otf"),mapping,notice,variable=src==variable)
    save_json(output/"font-check.json",dict(count=len(mapping),omitted=skipped,
        index=digest(audit/"index.tsv"),static=digest(static),variable=digest(variable),
        files={f.name:digest(f) for f in output.iterdir() if f.is_file() and f.name!="font-check.json"}))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("audit",type=Path)
    p.add_argument("archive",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--label",default="variable-g")
    p.add_argument("--count",type=int,default=2706)
    a=p.parse_args()
    run(a.root,a.audit,a.archive,a.output,a.label,a.count)
