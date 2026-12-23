"""Cache input features and separate evaluation targets for sparse 13-size trials."""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive_study import acquire
from comparison import read
from metrics import save_json
from panels_data import GROUP,PARTS,LEVELS,load
from panels_features import BAND,BLOCK,batches
from prepare import digest
from quality import compare
from scale_data import teach


def config(root,part):
    src=root/GROUP/part/"seed.json"
    return {"seed":digest(src),"levels":list(LEVELS),"band":BAND,"block":BLOCK,"schema":1}


def study(root,part,limit=None):
    folder=root/GROUP/part
    teacher,order,batch,priority=load(root,part)
    raw=teach(teacher,512)
    stop=limit if limit else len(raw)
    paths=batch["paths"][:stop]
    epoch=monotonic()
    scores=[]
    inputs=[]
    for j,ids,values,compiled,clip in batches(paths,raw[:stop]):
        length=len(next(iter(compiled.values())))
        end=j+length
        path=folder/f"features-{j:05}.npz"
        if not limit:
            np.savez(path,ids=ids,x=values)
        # Only after all input features in this batch have been written,
        # collect labels. The learned model uses just the fit split.
        target=acquire(teacher,{s:range(j,end) for s in LEVELS})
        proof=compare(target,compiled,clip,teacher.ids[j:end])
        failures=np.array([[[int(d[str(s)]["changed"] or d[str(s)]["overflow"]),
                              d[str(s)]["lost"]] for s in LEVELS] for d in proof["rows"]],np.uint8)
        scores.append(failures)
        response=np.zeros(len(ids),np.uint8)
        for col,s in enumerate(LEVELS):
            at=ids[:,0]%len(LEVELS)==col
            i,y,x=ids[at].T
            response[at]=target[s][i//len(LEVELS)-j,y,x]
        if not limit:
            label=folder/f"answers-{j:05}.npy"
            np.save(label,response)
            inputs.append({"start":j,"count":length,"features":digest(path),"target":digest(label)})
        if j%(BLOCK*5)==0 or end==stop:
            print(part,end,len(values),values.shape[1],proof["passed"],round(monotonic()-epoch,2),flush=True)
    losses=np.concatenate(scores)
    if not limit:
        save_json(folder/"features.json",{"config":config(root,part),"order":order,
             "blocks":inputs,"failures":losses.tolist()})
    print(part,len(losses),len(losses)-losses[:,:,0].any(1).sum(),losses[:,:,0].sum(0).tolist(),flush=True)


def read_blocks(root,part,*,training=False):
    if training and part!="fit":
        raise ValueError("labels restricted to fit glyphs")
    folder=root/GROUP/part
    record=read(folder/"features.json")
    if record["config"]!=config(root,part):
        raise ValueError("stale ranking features")
    first=0
    for block in record["blocks"]:
        if block["start"]!=first:
            raise ValueError("missing input block")
        file=folder/f"features-{first:05}.npz"
        if digest(file)!=block["features"]:
            raise ValueError("substituted features")
        with np.load(file,allow_pickle=False) as archive:
            idx,x=archive["ids"],archive["x"]
        y=None
        if training:
            path=folder/f"answers-{first:05}.npy"
            if digest(path)!=block["target"]:
                raise ValueError("substituted labels")
            y=np.load(path,allow_pickle=False)
        n=block["count"]
        idx[:,0]-=first*len(LEVELS)
        if (len(x)!=len(idx) or y is not None and len(y)!=len(idx) or np.any(idx<0)
            or np.any(idx[:,0]>=n*len(LEVELS))):
            raise ValueError("invalid site index")
        yield n,idx,x,y
        first+=n
    if first!=len(record["failures"]):
        raise ValueError("incomplete panel coverage")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=PARTS)
    p.add_argument("--limit",type=int)
    a=p.parse_args()
    study(a.root,a.part,a.limit)
