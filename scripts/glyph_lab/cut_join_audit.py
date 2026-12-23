"""Score complete image-derived KAGE on hidden MJ drawings and real OTFs."""
import argparse
from pathlib import Path

import numpy as np

from band_dictionary import splits
from band_model import geometry,similarity
from comparison import read
from cut_match import RADIUS
from metrics import save_json
from outline import compile_otf
from prepare import digest
from quality import metrics
from style_review import STYLES
from terminal_data import source

SIZES=(24,48,128)


def truth(program,deps):
    result={}
    for q in splits(program,deps):
        s=(200.-q["span"]) if q["flip"] else q["span"]
        result.setdefault((q["axis"],s),{})[q["flip"]]=q
    return [dict(axis=k[0],position=k[1],parts=[v[0],v[1]])
            for k,v in result.items() if len(v)==2]


def correct(program,row,labels):
    a,b=row["sizes"]
    pred=row["candidate"]
    if len(pred.split("$"))!=a+b:
        raise ValueError("invalid composed proposal")
    pieces=[dict(axis=row["axis"],span=row["position"],flip=0,idx=range(a)),
            dict(axis=row["axis"],span=200.-row["position"],flip=1,idx=range(a,a+b))]
    shape=[geometry(pred,q) for q in pieces]
    answers=[]
    for label in labels:
        if row["axis"]!=label["axis"] or abs(row["position"]-label["position"])>RADIUS:
            continue
        related=[similarity(geometry(program,q),s) for q,s in zip(label["parts"],shape,strict=True)]
        answers.append(sum(related))
    return max(answers,default=-1)


def track(directory,part,method,ids,inputs,programs,deps):
    proposed=directory/"proposals.json"
    doc=read(proposed)
    if doc["config"]["policy"]!=method or doc["population"]!=len(ids):
        raise ValueError("wrong query roster")
    results=[]
    for item,ref in zip(doc["rows"],doc["config"]["positions"],strict=True):
        if item["i"]!=ref:
            raise ValueError("invalid order")
        v=item["options"][item["selected"]]
        labels=truth(programs[ref],deps)
        hits=correct(programs[ref],v,labels)
        results.append({"i":ref,"id":ids[ref],"paired":bool(labels),"equal":hits,
             "strokes":sum(v["sizes"]),"true_strokes":programs[ref].count("$")+1,
             "score":v["score"],"start":v["register"]["before"],"fit":v["register"]["after"],
             "program":v["candidate"],"approved":False})
    files={}
    for width,gothic in STYLES:
        style="gothic" if gothic else str(width)
        path=directory/f"{style}.otf"
        temporary=path.with_suffix(".tmp")
        opts={"dependencies":deps,"gothic":gothic,"weight":width}
        expected,_,prior=compile_otf(dict(opts,glyphs=[programs[r["i"]] for r in results]),SIZES)
        ink,_,clip=compile_otf(dict(opts,glyphs=[r["program"] for r in results]),SIZES,
                                  font_output=temporary)
        temporary.replace(path)
        files[style]=digest(path)
        for j,row in enumerate(results):
            change={s:metrics(expected[s][j],ink[s][j]) for s in SIZES}
            row[style]={"structural":not any(v["changed"] for v in change.values()),
                "missing":any(v["lost"] for v in change.values()),
                "clip":any(j+1 in clip[s] for s in SIZES),
                "target_clip":any(j+1 in prior[s] for s in SIZES),
                "iou":change[128]["iou"]}
    summary={"glyphs":len(ids),"tested":len(results),"eligible":sum(bool(truth(p,deps)) for p in programs),
      "location":sum(q["equal"]>=0 for q in results),
      "one_or_more":sum(q["equal"]>=1 for q in results),"same_pair":sum(q["equal"]==2 for q in results),
      "same_strokes":sum(q["strokes"]==q["true_strokes"] for q in results),
      "mincho":float(np.mean([q["400"]["iou"] for q in results])),
      "gothic":float(np.mean([q["gothic"]["iou"] for q in results])),
      "pass400":sum(q["400"]["structural"] and not q["400"]["clip"] for q in results),
      "pass_all":sum(all(q[k]["structural"] and not q[k]["clip"] for k in files) for q in results)}
    save_json(directory/"audit.json",dict(inputs=inputs,hash=digest(proposed),fonts=files,
        summary=summary,rows=results))
    print(part,method,summary,flush=True)


def run(root,folder,part,view,method):
    if part=="gj":
        raise ValueError("GJ KAGE is not known truth")
    q=folder/f"search-{part}-{view}.json"
    d=folder/f"join-{part}-{view}-{method}"
    if read(d/"proposals.json")["config"]["search"]!=digest(q):
        raise ValueError("unknown prediction")
    # Only the frozen program is scored. No ground truth enters the compiler upstream.
    labels,programs,deps,_=source(root,part)
    track(d,part,method,[r["id"] for r in labels],digest(q),programs,deps)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("part",choices=("validation","test","confirm","reserve512"))
    p.add_argument("methods",nargs="+",choices=("counted","projection","encoded"))
    p.add_argument("--view",default="ref",choices=("ref","src","dst"))
    a=p.parse_args()
    for m in a.methods:
        run(a.root,a.folder,a.part,a.view,m)
