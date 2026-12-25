"""Evaluate virtual observations as a way of improving single-view recovery.

A forecast is produced before receiving answers. These masks are intended
to guide the fit at unobserved sizes, never to score it.
"""
import argparse
from pathlib import Path

import numpy as np
import torch
from adaptive import ranking
from adaptive_study import acquire
from comparison import read
from large_input import QUERY
from metrics import save_json
from panels_data import GROUP,LEVELS,load
from panels_net import forecast,load as models,signature
from panels_policy import file_data,policy,priorities,simulate
from panels_study import read_blocks
from preflight import pack
from prepare import digest
from quality import metrics
from single_precision import render

RECIPE=("prior","estimate","sign","robust","reserve","sensitive","alternate","mean")
GROUP_OUT="virtual"


def convert(z,x,recipe):
    if recipe not in RECIPE or not np.isfinite(z).all():
        raise ValueError("unknown observed mask policy")
    logits,mean,spread=z.T
    signs=x[:,1]
    peer=np.isin(x[:,0],QUERY)
    core=x[:,2].astype(bool)|x[:,3].astype(bool)|x[:,4].astype(bool)
    amount=logits/(1.+spread)
    update={"prior":signs,"estimate":logits,"sign":amount+.5*signs,
            "robust":amount+1.5*signs,"reserve":amount+3.*signs,
            "sensitive":np.where(core,amount,signs),"alternate":np.where(peer,signs,amount),
            "mean":mean}[recipe]
    return np.where(update>=0,1.,-1.)


def apply(initial,ids,x,values,recipe):
    result={s:t.copy() for s,t in initial.items()}
    goal=convert(values,x,recipe)
    for j,s in enumerate(LEVELS):
        mask=ids[:,0]%len(LEVELS)==j
        idx,y,z=ids[mask].T
        coords=(idx//len(LEVELS),y,z)
        if not np.all((result[s][coords]>=128)==(x[mask,1]>0)):
            raise ValueError("cached sites differ from measured outline")
        estimates=np.rint(np.clip(127.5+values[mask,1],0.,255.))
        result[s][coords]=np.where(goal[mask]>0,np.maximum(128,estimates),np.minimum(127,estimates))
    return result


def compare(initial,goal):
    n=len(next(iter(initial.values())))
    flags=np.zeros((n,len(LEVELS),2),bool)
    for j,s in enumerate(LEVELS):
        wrong=((initial[s]>=128)!=(goal[s]>=128)).any((1,2))
        for i in np.flatnonzero(wrong):
            item=metrics(goal[s][i],initial[s][i])
            flags[i,j]=[item["changed"],item["lost"]]
    return flags


def evaluate(root,part):
    teacher,order,batch,_=load(root,part)
    paths=batch["paths"]
    readers=models(root)
    pos=0
    directory=root/GROUP_OUT/part
    directory.mkdir(parents=True,exist_ok=True)
    flags={name:[] for name in RECIPE}
    for n,ids,x,_ in read_blocks(root,part):
        init,_,overflow=render(pack(paths[pos:pos+n]),"mj",LEVELS)
        if any(overflow.values()):
            raise ValueError("invalid render")
        estimates=forecast(readers,x)
        outputs={method:apply(init,ids,x,estimates,method) for method in RECIPE}
        actual=acquire(teacher,{s:range(pos,pos+n) for s in LEVELS})
        for name,trial in outputs.items():
            flags[name].append(compare(trial,actual))
        pos+=n
        if pos%360==0:
            print(part,pos,flush=True)
    table={name:np.concatenate(values) for name,values in flags.items()}
    baseline=np.asarray(read(root/GROUP/part/"features.json")["failures"])
    if not np.array_equal(baseline,table["prior"]):
        raise ValueError("incorrect comparison cohort")
    ranks=ranking(priorities(*file_data(root,part),policy(root)[0]))
    data={}
    for name,z in table.items():
        counts=simulate(ranks,z)
        small=z[:,[LEVELS.index(s) for s in QUERY]]
        changes=z[:,:,0].sum(0).tolist()
        five=int((~small[:,:,0].any(1)).sum())
        print(part,name,counts[0],five,changes,flush=True)
        data[name]={"simulation":counts,"five":five,"per_size":changes}
    store=directory/"forecast.npz"
    np.savez_compressed(store,**table)
    save_json(directory/"forecast.json",{"config":{"order":order,"models":signature(root),
        "feature":digest(root/GROUP/part/"features.json")},"trials":data,"flags":digest(store)})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part")
    a=p.parse_args()
    torch.set_num_threads(1)
    evaluate(a.root,a.part)
