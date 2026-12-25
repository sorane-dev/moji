"""Calibrate missing start recovery separately from edits to a real catalogue."""
import argparse
from pathlib import Path

import numpy as np
from comparison import read
from edit_proof import build,screen
from entry_data import HEADS,KEY,dataset,rewrite
from entry_model import MODES,calibrate,selection,stats,margin
from metrics import save_json
from peer_data import load
from prepare import digest
from terminal_data import source

TOLERANCE=16.


def scores(root,models,part):
    if not models or len(set(models))!=len(models):
        raise ValueError("need distinct start classifiers")
    logits=[]
    sources={}
    for name in models:
        data=root/KEY/name/f"scores-{part}.json"
        doc=read(data)
        p=data.with_suffix(".npy")
        if (doc["selection"]!=selection(root,name)[1] or doc["logits"]!=digest(p) or
            doc["part"]!=part or doc["images"]!=digest(root/KEY/part/"index.json")):
            raise ValueError("changed observations or model")
        values=np.load(p,allow_pickle=False)
        logits.append(values)
        sources[name]=digest(data)
    return np.stack(logits),sources


def threshold(root,models):
    # Never tune on the current GJ definitions. They are hypotheses themselves.
    people=load(root)
    _,data,valid=dataset(root,"peer",verify=True)
    z,stamp=scores(root,models,"peer")
    y=data[:,2].astype(int)
    marked=np.asarray([people[int(i)]["partition"]=="cal" for i in data[:,0]])
    mask=(y>=0)&valid
    avg=z.mean(0)
    fit=marked&mask
    test=~marked&mask
    settings=calibrate(y[fit],avg[fit])
    predicted,gap=margin(avg[test])
    accepted=gap>settings["threshold"]
    control=stats(y[test],predicted,accepted)
    agree=(z[:,test].argmax(2)==predicted[None,:]).all(0)
    both=stats(y[test],predicted,accepted&agree)
    print("peer",settings,"test",control,"agree",both,flush=True)
    return {"fit":settings,"test":control,"consensus":both,"peer":stamp}


def proposals(root,models,*,general=False):
    config=threshold(root,models)
    rows,programs,_,_=source(root,"gj")
    _,data,valid=dataset(root,"gj",verify=True)
    logits,stamp=scores(root,models,"gj")
    votes=logits.argmax(2)
    guess,gap=margin(logits.mean(0))
    config.update(gj=stamp,window=TOLERANCE,models=models,general=general)
    proposals=[]
    for trial in np.flatnonzero(valid&(data[:,2]>=0)&(data[:,2]!=guess)):
        i,k,label,h,x,y,*_=data[trial]
        i,k,h=int(i),int(k),int(h)
        target=HEADS[guess[trial]]
        if not general and (h!=0 or target==0):
            continue
        agree=(votes[:,trial]==guess[trial]).all()
        strong=bool(gap[trial]>config["fit"]["threshold"] and agree)
        before=programs[i]
        if h!=HEADS[int(label)] or rewrite(before,k,h)!=before:
            raise ValueError("unexpected original stroke")
        after=rewrite(before,k,target)
        proposals.append({"id":rows[i]["id"],"master":i,"trial":int(trial),
            "cursive":bool(rows[i]["cursive"]),"pen":k,"x":float(x),"y":float(y),
            "old":h,"position":target,"original":before,"candidate":after,
            "prior":[before.split("$")[k]],"new":after.split("$")[k],
            "strong":strong,"score":float(gap[trial]),"operator":"entry",
            "caption":f"{k+1}画目　縦画の始筆 {h} → {target}","approved":False})
    return config,proposals


def region(batch,s):
    p=(np.arange(s)+.5)*200/s
    x,y=np.array([(v["x"],v["y"]) for v in batch]).T[:,:,None,None]
    return (np.abs(x-p[None,None,:])<=TOLERANCE)&(np.abs(y-p[None,:,None])<=TOLERANCE)


def run(root,label,models,*,general=False):
    base=root/KEY/label
    config,rows=proposals(root,models,general=general)
    print(label,len(rows),sum(v["strong"] for v in rows),flush=True)
    if not (base/"safeguards.json").exists():
        screen(root,base,rows,config,region)
    build(root,base,config,"文選　縦画の始筆",
          "既知のMJ文字で学習した候補です。始筆の周辺と字形全体を比較し、書体やサイズを変えた検査も行いました。公開用定義は変更していません。")
    report=read(base/"safeguards.json")
    save_json(base/"screen.json",{"source":digest(base/"safeguards.json"),
        "proposed":len(rows),"confident":sum(r["strong"] for r in rows),
        "accepted":sum(r["strong"] and r["primary"] for r in report["rows"])})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label")
    p.add_argument("models",nargs="+",choices=MODES)
    p.add_argument("--general",action="store_true")
    a=p.parse_args()
    run(a.root,a.label,a.models,general=a.general)
