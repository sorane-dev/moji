"""Mine lossless KAGE building blocks before any stylistic optimisation.

Learn a dictionary by accounting for actual bytes of explicit programmes
and the new dependencies together. Only adjacent, ordered, distinct strokes
in a rectangle are candidates. Never move a stroke, change its class or hide
a whole single-use glyph behind a reference. Each admitted motif must occur
in multiple distinct non-cursive masters. Verify exact Rust expansion and the
complete pre/post CFF table at each weight, independently of any raster score.
"""
import argparse
import hashlib
import json
import subprocess
from collections import Counter,defaultdict
from pathlib import Path

from catalogue_quality import FACES, aggregate,baseline,execute,identity
from comparison import read
from metrics import save_json
from outline import compile_otf
from prepare import RECORDED,ROOT,VISUAL,digest
from style_review import STYLES

GROUP="factor"
CHECK=ROOT/"target/release/examples/glyph_factor"
MIN_SUPPORT=5
MAX_BARS=4
PREFIX="gj-"


def pattern(pens):
    """Keep either repeated parallel strokes or connected sides of a box."""
    if not 2<=len(pens)<=MAX_BARS:
        return None
    data=[p.split(":") for p in pens]
    if any(len(v)!=7 or int(v[0]) not in (1,101) for v in data):
        return None
    coords=[t[3:] for t in data]
    axes=[sorted(set(s for v in coords for s in v[u::2]),key=float) for u in (0,1)]
    if any(len(a)!=2 or float(a[1])-float(a[0])<8 for a in axes):
        return None
    frame={tuple(coords[i]) for i in range(len(pens))}
    if len(frame)!=len(pens):
        return None
    normal=[]
    directions=[]
    for v in data:
        x,y,a,b=v[3:]
        if not ((x==a)^(y==b)) or float(a)<float(x) or float(b)<float(y):
            return None
        directions.append("h" if y==b else "v")
        scaled=[str(200*axes[i%2].index(k)) for i,k in enumerate(v[3:])]
        normal.append(":".join(v[:3]+scaled))
    # A corner alone is often shared by unrelated structures. It has neither
    # the semantics of repeated parallel bars nor those of an enclosure.
    if len(pens)==2 and len(set(directions))!=1:
        return None
    tag="".join(directions)
    source="$".join(normal)
    label=PREFIX+tag+"-"+hashlib.sha256(source.encode()).hexdigest()[:5]
    box=[axes[v][i] for i in range(2) for v in range(2)]
    ref=":".join(["99","0","0",*box,label])
    return label,source,ref


def candidates(lines):
    groups=defaultdict(list)
    glossary={}
    for name,text in lines:
        if int(name[2:]) in RECORDED|VISUAL:
            continue
        pens=text.split("$")
        for j in range(len(pens)-1):
            for n in range(2,min(MAX_BARS,len(pens)-1,len(pens)-j)+1):
                chunk=pens[j:j+n]
                motif=pattern(chunk)
                if motif is None:
                    continue
                label,source,ref=motif
                if glossary.setdefault(label,source)!=source:
                    raise ValueError("motif collision")
                gain=len("$".join(chunk).encode())-len(ref.encode())
                if gain>0:
                    groups[label].append((name,j,n,ref,gain))
    return groups,glossary


def learn(lines):
    groups,defs=candidates(lines)
    occupied=defaultdict(set)
    admitted={}
    placements=defaultdict(list)
    while groups:
        possible=[]
        for name,hits in groups.items():
            used=defaultdict(set)
            chosen=[]
            for row in sorted(hits,key=lambda v:(-v[-1],v[0],v[1])):
                glyph,j,n,_,_=row
                cover=set(range(j,j+n))
                if cover&(used[glyph]|occupied[glyph]):
                    continue
                used[glyph].update(cover)
                chosen.append(row)
            cost=len(name)+len(defs[name])+6
            net=sum(r[-1] for r in chosen)-cost
            if net>0 and len(used)>=MIN_SUPPORT:
                possible.append((net,name,chosen))
        if not possible:
            break
        gain,key,accepted=max(possible)
        admitted[key]=defs[key]
        for name,j,n,ref,_ in accepted:
            placements[name].append((j,n,ref))
            occupied[name].update(range(j,j+n))
        del groups[key]
    changes=[]
    for key,text in lines:
        if key not in placements:
            continue
        pens=text.split("$")
        edits=sorted(placements[key])
        for i,n,ref in reversed(edits):
            pens[i:i+n]=[ref]
        changes.append({"id":key,"original":text,"candidate":"$".join(pens),
            "edits":edits,"approved":False})
    return admitted,changes


def same_expansion(deps,add,items):
    data={"dependencies":deps,"additions":add,
        "pairs":[[r["original"],r["candidate"]] for r in items]}
    ans=json.loads(subprocess.check_output([CHECK],input=json.dumps(data).encode()))
    if len(ans)!=len(items) or any(x is not True for x in ans):
        raise ValueError("nonidentical ordered stroke expansion")


def confirm(root,doc,directory,definitions,changes):
    deps=identity()[1]
    same_expansion(deps,definitions,changes)
    winners={r["id"]:r for r in changes}
    if not changes or len(winners)!=len(changes):
        raise ValueError("ambiguous factoring")
    original=[(r["id"],r["program"]) for r in doc["rows"]]
    revised=[(name,winners.get(name,{}).get("candidate",program)) for name,program in original]
    after=execute(revised,deps|definitions,intrinsic=True)
    for a,b in zip(doc["rows"],after["rows"],strict=True):
        for key in FACES:
            x,y=a[key],b[key]
            for part in ("iou","topology","connectivity","status"):
                if x[part]!=y[part]:
                    raise ValueError(f'unexpected quality change {a["id"]} {key} {part}')
            for k in x["naturalness"]:
                if k in ("unnecessary_flatten","raw_component_count","component_count","raw_stroke_count"):
                    continue
                if x["naturalness"][k]!=y["naturalness"][k]:
                    raise ValueError(f'unexpected naturalness {a["id"]} {key} {k}')
    before=aggregate(doc)
    now=aggregate(after)
    save_json(directory/"report.json",after)
    if before["cursive"]!=now["cursive"]:
        raise ValueError("changed cursive glyph")
    for name,row in now["axes"].items():
        ref=before["axes"][name]
        print(name,ref["overall"],row["overall"],ref["scores"],row["scores"],flush=True)
        for metric,v in row["scores"].items():
            base=ref["scores"][metric]
            if (v<base if metric=="kage_craft" else v!=base):
                raise ValueError(f"unexpected quality change in {metric}")
    stamps={}
    for weight,gothic in STYLES:
        tag="gothic" if gothic else str(weight)
        output=[]
        for stage,items,parts in (("before",original,deps),("after",revised,deps|definitions)):
            path=directory/f"{tag}-{stage}.otf"
            compile_otf({"glyphs":[p for _,p in items],"dependencies":parts,
                "weight":weight,"gothic":gothic},(),font_output=path)
            output.append(digest(path))
        if output[0]!=output[1]:
            raise ValueError(f"changed binary font {tag}")
        stamps[tag]=output[0]
        print(tag,"identical",output[0],flush=True)
    saved=sum(len(r["original"])-len(r["candidate"]) for r in changes)-sum(len(k)+len(v)+6 for k,v in definitions.items())
    if saved<=0:
        raise ValueError("factoring did not save space")
    frequencies=Counter(e[2].split(":")[7] for r in changes for e in r["edits"])
    result={"before":before,"after":now,"fonts":stamps,"auditor":digest(CHECK),"n":len(changes),
        "saved":saved,"components":dict(frequencies),"dependencies":definitions,"edits":changes}
    save_json(directory/"factor.json",result)
    print("verified",len(changes),saved,now["all"]["legacy"],flush=True)


def run(root):
    folder=root/GROUP
    doc=baseline(root)
    defs,changes=learn([(r["id"],r["program"]) for r in doc["rows"]])
    print("dictionary",len(defs),"changes",len(changes),flush=True)
    folder.mkdir()
    confirm(root,doc,folder,defs,changes)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    run(p.parse_args().root)
