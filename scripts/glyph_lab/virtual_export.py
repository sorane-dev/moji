"""Single PNG inference with frozen five-grid protections and virtual targets."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import torch
from comparison import read
from large_input import QUERY
from metrics import save_json
from panel_surrogate import GROUP_OUT,apply
from panels_data import GROUP,LEVELS,load
from panels_features import view,BLOCK
from panels_fit import SIZES,fit
from panels_net import forecast,load as models,signature
from panels_study import read_blocks
from peer_bridge import policy as peer
from preflight import pack
from prepare import digest
from scale_data import teach
from single_precision import render

KEEP=(*QUERY,512)
MODE="mean"


def settings(root,recipe=MODE):
    return {"peer":peer(root)[1],"network":signature(root),"recipe":recipe,
            "keep":list(KEEP),"levels":list(LEVELS)}


def virtual(root,paths,images,*,cached=None,recipe=MODE):
    readers=models(root)
    if len(paths)!=len(images) or images.shape[1:]!=(512,512) or images.dtype!=np.uint8:
        raise ValueError("incomplete 512 view")
    if cached is None:
        def extract():
            for j in range(0,len(images),BLOCK):
                subset=paths[j:j+BLOCK]
                index,x,tiles,over=view(subset,images[j:j+BLOCK])
                if any(over.values()):
                    raise ValueError("clipped forecast")
                yield len(subset),index,x,tiles
        cached=extract()
    i=0
    result=[]
    for n,index,x,tiles in cached:
        estimate=apply(tiles,index,x,forecast(readers,x),recipe)
        for k in range(n):
            target={s:tiles[s][k] if s in QUERY else estimate[s][k] for s in LEVELS}
            target[512]=images[i+k]
            result.append(target)
        i+=n
    if i!=len(images):
        raise ValueError("missing virtual masks")
    return result


def infer(root,batch,images,*,cached=None,recipe=MODE):
    data=virtual(root,batch["paths"],images,cached=cached,recipe=recipe)
    return fit(batch,data,protect=KEEP)


def audit(teacher,batch,folder,cfg,base):
    doc=read(folder/"predicted.json")
    file=folder/"predicted.json.gz"
    if doc["config"]!=cfg or digest(file)!=doc["vectors"]:
        raise ValueError("changed prediction")
    with gzip.open(file,"rt") as f:
        predicted=json.load(f)
    export=folder/"local.otf"
    result,byte_count,leak=render(predicted,"mj",SIZES,out=export)
    if any(leak.values()):
        raise ValueError("clipped export")
    from quality import compare as score
    # No teacher masks other than 512 are requested until export.
    rates={}
    changed=[]
    disappeared=[]
    for s in SIZES:
        truth=teach(teacher,s)
        evaluation=score({s:truth},{s:result[s]},{s:[]},teacher.ids)
        rates[s]=evaluation["sizes"][str(s)]
        changed.append([not r["pass"] for r in evaluation["rows"]])
        disappeared.append([bool(r[str(s)]["lost"]) for r in evaluation["rows"]])
    flags=np.asarray(changed).T
    lost=np.asarray(disappeared).T
    previous=base.any(1)
    final=flags.any(1)
    five=flags[:,[SIZES.index(s) for s in KEEP]].any(1)
    prev5=base[:,[LEVELS.index(s) for s in QUERY]].any(1)
    check,_,_=render(batch,"mj",QUERY)
    for s in QUERY:
        z=score({s:check[s]},{s:result[s]},{s:[]},teacher.ids)
        if z["passed"]!=len(flags):
            raise ValueError("observed a protected structure change")
    stats={"n":len(flags),"before":int((~previous).sum()),"after":int((~final).sum()),
        "lost":int(lost.any(1).sum()),"improved":int((previous&~final).sum()),
        "worse":int((~previous&final).sum()),"five":int((~five).sum()),
        "five_gained":int((prev5&~five).sum()),"five_lost":int((~prev5&five).sum()),
        "native":rates[512]["iou"],"bytes":byte_count}
    save_json(folder/"export.json",{"config":cfg,"proposal":digest(folder/"predicted.json"),
        "summary":stats,"font":digest(export),"rates":rates,"failed":flags.tolist(),
        "missing":lost.tolist()})
    print(cfg["part"],stats,flush=True)


def run(root,part,recipe=MODE):
    teacher,order,batch,_=load(root,part)
    paths=batch["paths"]
    folder=root/(GROUP_OUT if recipe==MODE else f"{GROUP_OUT}-{recipe}")/part
    folder.mkdir(exist_ok=True,parents=True)
    info=root/GROUP/part/"features.json"
    cfg={"part":part,"ordering":order,"data":digest(info),"model":settings(root,recipe)}
    def blocks():
        j=0
        for n,ids,x,_ in read_blocks(root,part):
            tiles,_,leak=render(pack(paths[j:j+n]),"mj",LEVELS)
            if any(leak.values()):
                raise ValueError("invalid initial outline")
            yield n,ids,x,tiles
            j+=n
    if not (folder/"predicted.json").exists():
        result,decisions=infer(root,batch,teach(teacher,512),cached=blocks(),recipe=recipe)
        out=folder/"predicted.json.gz"
        with gzip.open(out,"wt") as f:
            json.dump(result,f)
        save_json(folder/"predicted.json",{"config":cfg,"decisions":decisions.tolist(),"vectors":digest(out)})
    base=np.asarray(read(info)["failures"],bool)[:,:,0]
    audit(teacher,batch,folder,cfg,base)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part")
    p.add_argument("--recipe",default=MODE,choices=(MODE,"robust","reserve","sign"))
    args=p.parse_args()
    torch.set_num_threads(1)
    run(args.root,args.part,args.recipe)
