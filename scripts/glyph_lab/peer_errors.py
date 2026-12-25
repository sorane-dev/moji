"""Separate observation errors from outline errors in one-image reading."""
import argparse
from pathlib import Path
import numpy as np
import torch
from critical import windows,sensitive
from fidelity import Master
from highres import ACGJM
from large_input import SIDE,QUERY
from metrics import save_json
from micro_data import crops,exact
from prepare import digest
from quality import metrics
from scale_data import teach
from transfer_data import batches
from transfer_net import Peer, compute
from voting import binarize

GROUP="conditional-pixels"
PARTS=("fit","validation","independent","audit","challenge","gj")
SIZES=QUERY[:2]


def sample(fields,raw,net,s):
    scores,_=compute(fields,s,len(raw),net.adapters[s],net.policy[s])
    c=fields[f"idx{s}"].astype(int)
    idx=tuple(c)
    tiles,points=crops(raw,idx,s)
    area=exact(tiles,points,s)
    encoded=np.column_stack([area,fields[f"z{s}"],scores[idx],fields[f"x{s}"]])
    return scores,c,tiles,encoded


def run(root,part):
    folder=root/GROUP/part
    folder.mkdir(parents=True,exist_ok=True)
    net=Peer(root)
    observations={s:[] for s in SIZES}
    summaries={s:[] for s in QUERY}
    ids=[]
    for start,block,_,fields in batches(root,part):
        original=Master(ACGJM,[{"id":v} for v in block])
        sources=teach(original,SIDE)
        ids.extend(block)
        for s in QUERY:
            if s in SIZES:
                z,c,tiles,e=sample(fields,sources,net,s)
            else:
                z,_=compute(fields,s,len(block),net.adapters[s],net.policy[s])
                c=fields[f"idx{s}"].astype(int)
            output=binarize(z)
            ref=teach(original,s)
            wrong=(ref>=128)!=(output>=128)
            critical=sensitive(windows(ref,tuple(c)))
            cases=wrong[tuple(c)]
            index=np.bincount(c[0,cases],minlength=len(block))
            important=np.bincount(c[0,cases&critical],minlength=len(block))
            batch=[]
            for j,(a,b) in enumerate(zip(ref,output,strict=True)):
                q=metrics(np.where(a>=128,255,0).astype(np.uint8),b)
                row=[q["changed"],q["lost"],int(wrong[j].sum()),int(index[j]),int(important[j])]
                batch.append(row)
                summaries[s].append(row)
            if s in SIZES:
                truth=ref[tuple(c)]
                guess=output[tuple(c)]
                c[0]+=start
                labels=np.column_stack([truth,guess,critical,np.asarray(batch)[c[0]-start,0]]).astype(np.uint8)
                observations[s].append((c.T,tiles,e,labels))
        if start%640==0:
            print(part,start,flush=True)
    report={"n":len(ids),"policy":net.token,"ids":ids,"results":{}}
    for s in QUERY:
        failed,lost,any_err,inspected,danger=np.array(summaries[s]).T
        doc=report["results"][s]={"failed":int(failed.sum()),"lost":int(lost.sum()),
            "errors":int(any_err.sum()),"outside":int((any_err-inspected).sum()),
            "critical":int(danger.sum()),"fail_no_critical":int((failed*(danger==0)).sum())}
        if s in SIZES:
            a,b,x,y=[np.concatenate(cols) for cols in zip(*observations[s],strict=True)]
            path=folder/f"grid{s}.npz"
            np.savez(path,idx=a,tiles=b,x=x,y=y)
            doc["source"]=digest(path)
            use=((y[:,0]>=128)!=(y[:,1]>=128))&(y[:,2]>0)
            doc["label_range"]=[int(np.count_nonzero(use&(np.abs(y[:,0].astype(float)-127.5)<limit))) for limit in [1,2,3,6,12,30]]
            doc["score_range"]=[int(np.count_nonzero(use&(np.abs(x[:,4])<limit))) for limit in [.25,.5,1,2,4,8]]
        print(part,s,doc,flush=True)
    save_json(folder/"summary.json",report)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("parts",nargs="+",choices=PARTS)
    a=p.parse_args()
    torch.set_num_threads(1)
    for key in a.parts:
        run(a.root,key)
