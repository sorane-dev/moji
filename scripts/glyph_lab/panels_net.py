"""Calibrate per-site coverage and accumulate risk for 12 missing views.

Train on fit glyphs only. The network learns a correction to a physical
integrator and a logit temperature, plus a separate sign-classification head.
There are no identifiers, cross-glyph inputs or reference renders in inference.
"""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from scipy.special import expit
from comparison import read
from metrics import save_json
from panels_data import GROUP,LEVELS
from panels_study import read_blocks
from prepare import digest

EPOCHS=26
BATCH=1536
SEEDS=(861370,861371,861372)
DIM=87


def inputs(x):
    if x.ndim!=2 or x.shape[1]!=DIM or not np.isfinite(x).all():
        raise ValueError("unexpected feature layout")
    grids=x[:,0,None]==np.asarray(LEVELS)
    if not np.all(grids.sum(1)==1):
        raise ValueError("unknown output scale")
    values=x[:,5:13]
    diffs=values-values[:,3,None]
    fractions=values+.5-4*np.rint((values+.5)/4)
    return np.column_stack((np.arcsinh(x),np.arcsinh(diffs),grids,fractions)).astype(np.float32)


class Readout(nn.Module):
    def __init__(self):
        super().__init__()
        self.net=nn.Sequential(nn.Linear(DIM+16+len(LEVELS),96),nn.SiLU(),
            nn.Linear(96,96),nn.SiLU(),nn.Linear(96,40),nn.SiLU(),nn.Linear(40,3))

    def forward(self,x):
        z=self.net(x)
        anchor=torch.sinh(x[:,8])
        mu=anchor+z[:,0]
        logits=mu/(.12+F.softplus(z[:,1]))
        direct=anchor+z[:,2]
        return mu,logits,direct


def objective(model,x,y):
    mean,logits,direct=model(x)
    target=(y>=128).float()
    important=1.+1.6*(x[:,2]>0)+.7*(x[:,4]>0)
    ls=F.binary_cross_entropy_with_logits
    loss=ls(logits,target,reduction="none")+.62*ls(direct,target,reduction="none")
    loss+=.2*F.smooth_l1_loss(mean,y-127.5,reduction="none")
    return (loss*important).mean()


def train(root,seed):
    torch.manual_seed(seed)
    x=[];y=[]
    for n,_,v,target in read_blocks(root,"fit",training=True):
        x.append(inputs(v))
        y.append(target.astype(np.float32))
    a,b=map(torch.from_numpy,(np.concatenate(x),np.concatenate(y)))
    folder=root/GROUP/f"read-{seed}"
    folder.mkdir(exist_ok=False)
    config={"data":digest(root/GROUP/"fit/features.json"),"seed":seed,
            "sites":len(a),"epochs":EPOCHS,"batch":BATCH}
    start=monotonic()
    model=Readout()
    optimizer=torch.optim.AdamW(model.parameters(),lr=.00165,weight_decay=.004)
    schedule=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,EPOCHS,eta_min=8e-5)
    log=[]
    for e in range(EPOCHS):
        total=0.
        model.train()
        for idx in torch.randperm(len(a)).split(BATCH):
            optimizer.zero_grad(set_to_none=True)
            loss=objective(model,a[idx],b[idx])
            loss.backward()
            optimizer.step()
            total+=float(loss.detach())*len(idx)
        schedule.step()
        log.append(total/len(a))
        print(seed,e+1,round(log[-1],5),round(monotonic()-start,2),flush=True)
    file=folder/"model.pt"
    torch.save(model.state_dict(),file)
    save_json(folder/"model.json",{"config":config,"training":log,"weights":digest(file)})


def signature(root):
    files=[]
    for seed in SEEDS:
        folder=root/GROUP/f"read-{seed}"
        record=read(folder/"model.json")
        if record["config"]["seed"]!=seed or record["weights"]!=digest(folder/"model.pt"):
            raise ValueError("different model or seed")
        files.append(digest(folder/"model.json"))
    return files


def load(root):
    signature(root)
    models=[]
    for seed in SEEDS:
        model=Readout()
        path=root/GROUP/f"read-{seed}/model.pt"
        model.load_state_dict(torch.load(path,map_location="cpu",weights_only=True))
        models.append(model.eval())
    return models


@torch.inference_mode()
def forecast(models,x):
    if not len(x):
        return np.empty((0,3))
    tasks=torch.from_numpy(inputs(x)).split(4096)
    results=[]
    for b in tasks:
        parts=torch.stack([torch.stack(m(b),dim=1) for m in models])
        mean=parts.mean(0)
        spread=parts[:,:,0].std(0,unbiased=False)
        results.append(torch.stack((.72*mean[:,1]+.28*mean[:,2],mean[:,0],spread),dim=1))
    return torch.cat(results).numpy().astype(float)


def evidence(models,n,ids,x):
    group=ids[:,0]
    m=n*len(LEVELS)
    signs=x[:,1].astype(float)
    main,other,tiny=x[:,2:5].astype(bool).T
    core=main|tiny
    sensitive=core|other
    output=forecast(models,x)
    z,mean,spread=output.T
    if not np.isfinite(output).all():
        raise ValueError("invalid coverage forecast")
    def count(values):
        return np.bincount(group,weights=values,minlength=m)
    def price(logit,active):
        return count(np.logaddexp(0.,-signs*logit)*active)
    fine=price(z,core)
    weak=price(z,~core&other)
    corner=price(z,~sensitive)
    uncertainty=price(z/(1+spread),core)
    prior=price(x[:,8]*.9,core)
    mirror=price(np.clip(x[:,5],-18.,18.)*.6,core)
    margin=price(z*.5,core)
    split=price(x[:,6]*.7,core)
    data=np.column_stack((fine,weak,corner,uncertainty,prior,mirror,margin,split))
    return data.reshape(n,len(LEVELS),-1)


def estimate(root,part):
    folder=root/GROUP/part
    models=load(root)
    values=[evidence(models,n,ids,x) for n,ids,x,_ in read_blocks(root,part)]
    raw=np.concatenate(values)
    out=folder/"evidence.npy"
    np.save(out,raw)
    save_json(folder/"evidence.json",{"model":signature(root),"features":digest(folder/"features.json"),
               "output":digest(out)})
    print(part,raw.shape,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("phase",choices=("train","predict"))
    p.add_argument("--seed",type=int,choices=SEEDS)
    p.add_argument("--parts",nargs="+",default=["validation"])
    a=p.parse_args()
    torch.set_num_threads(1)
    if a.phase=="train":
        for seed in ([a.seed] if a.seed else SEEDS):
            train(a.root,seed)
    else:
        for part in a.parts:
            estimate(a.root,part)
