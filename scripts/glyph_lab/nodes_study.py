"""Independent event-level precision, recall and location error for each trained model."""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from metrics import save_json
from nodes_data import GROUP,examples,vertices
from nodes_predict import BINARY,decode,infer,interval
from panels_data import collection
from prepare import digest
from scipy.spatial import cKDTree
from transfer_data import GROUP as PEER

BATCH=48


def match(points,scores,target,radius):
    """Greedy maximum-confidence matching. Each truth can be claimed once."""
    if points.shape!=(len(scores),2) or target.shape!=(len(target),2) or radius<0:
        raise ValueError("bad matching request")
    result=np.full(len(points),-1,int)
    if len(target) and len(points):
        tree=cKDTree(target)
        d,j=tree.query(points,k=[1,2,3,4],distance_upper_bound=radius+1.e-7)
        used=set()
        for k in np.argsort(-scores,kind="stable"):
            for a,b in zip(j[k],d[k],strict=True):
                if b<=radius and a not in used:
                    result[k]=a
                    used.add(a)
                    break
    return result


def events(teacher,pred,radius):
    rows=[]
    total=0
    for k in range(len(teacher.ids)):
        p,attr=vertices(teacher,k)
        take=interval(pred["id"],k)
        xy=pred["points"][take]
        scores=pred["score"][take]
        idx=match(xy,scores,p,radius)
        good=idx>=0
        attrs=attr[np.maximum(idx,0)]
        classified=good&(pred["kind"][take]==attrs[:,1])
        exact=good&np.all(xy==p[np.maximum(idx,0)],axis=1)
        dirs=pred["direction"][take]
        tangents=(attrs[:,2:6].astype(float).reshape(-1,2,2)-128)/127
        aligned=good&((dirs*tangents).sum(2)>.96).all(1)
        rows.append(np.column_stack((scores,good,exact,classified,aligned)))
        total+=len(p)
    return total,np.concatenate(rows)


def summarize(total,records,threshold=None):
    table=records[np.argsort(-records[:,0],kind="stable")]
    if not len(table) or total<=0:
        raise ValueError("no vertices")
    values=table[:,0]
    progress=np.cumsum(table[:,1:],axis=0)
    ends=np.r_[np.nonzero(np.diff(values))[0],len(values)-1]
    f1=2*progress[:,0]/(total+np.arange(1,len(values)+1))
    if threshold is None:
        k=ends[np.argmax(f1[ends])]
        threshold=float(values[k])
    n=int(np.count_nonzero(values>=threshold))
    count,exact,kind,direction=map(int,progress[n-1] if n else np.zeros(4))
    return dict(total=total,n=n,threshold=float(threshold),hits=count,exact=exact,kind=kind,
                direction=direction,f1=2*count/(n+total),precision=count/max(n,1),recall=count/total)


def inputs(root,part,limit):
    teacher,order=collection(root,part)
    if limit:
        if not 1<=limit<=len(teacher.ids):
            raise ValueError("invalid subset")
        ids=np.arange(len(teacher.ids))*limit//len(teacher.ids)
        take=np.unique(ids,return_index=True)[1]
        teacher.ids=[teacher.ids[k] for k in take]
        teacher.gids=[teacher.gids[k] for k in take]
    return teacher,order


def predict(root,section,epoch,part,limit,device,*,origin=(0,0)):
    start=monotonic()
    base=root/GROUP/section
    log=read(base/"training.json")
    if not 1<=epoch<=len(log) or log[epoch-1]["epoch"]!=epoch:
        raise ValueError("incomplete training")
    fit=root/GROUP/"fit-4/manifest.json"
    setup=read(fit)
    if setup["split"]!=digest(root/PEER/"partition.json") or setup["patches"]!=log[epoch-1]["population"]:
        raise ValueError("changed detector inputs")
    tag=f"{part}-{limit}-{epoch:03}-{device}-{origin[0]}{origin[1]}"
    folder=base/tag
    file=folder/"predicted.npz"
    meta=folder/"audit.json"
    weights=base/f"epoch-{epoch:03}.bpk"
    teacher,order=inputs(root,part,limit)
    cfg=dict(weights=digest(weights),model=digest(BINARY),section=section,epoch=epoch,
             order=order,part=part,n=len(teacher.ids),origin=list(origin),device=device,source=digest(fit))
    if not file.exists():
        folder.mkdir(exist_ok=True)
        grids=[]
        values=[]
        for j in range(0,len(teacher.ids),BATCH):
            image=np.stack([examples(teacher,k) for k in range(j,min(j+BATCH,len(teacher.ids)))])
            indices,y=infer(image,weights,device=device,origin=origin)
            indices[:,0]+=j
            grids.append(indices)
            values.append(y)
        np.savez_compressed(file,index=np.concatenate(grids),logits=np.concatenate(values))
        save_json(meta,{"config":cfg,"output":digest(file),"seconds":round(monotonic()-start,2)})
    record=read(meta)
    if record["config"]!=cfg or record["output"]!=digest(file):
        raise ValueError("incorrect detector predictions")
    with np.load(file,allow_pickle=False) as arrays:
        return teacher,folder,decode(arrays["index"],arrays["logits"])


def measure(root,section,epoch,part,limit,device,*,origin=(0,0)):
    teacher,folder,pred=predict(root,section,epoch,part,limit,device,origin=origin)
    reference=folder.parent/f"validation-0-{epoch:03}-{device}-{origin[0]}{origin[1]}/summary.json"
    # Freeze thresholds from validation before considering any other group.
    fixed=None if part=="validation" else read(reference)["metrics"]
    data={}
    for radius in (0,1,4):
        total,values=events(teacher,pred,radius)
        data[str(radius)]=summarize(total,values,None if fixed is None else fixed[str(radius)]["threshold"])
        if radius==1:
            data["strict"]=summarize(total,values,4.)
    summary={"metrics":data,"predictions":digest(folder/"audit.json"),
             "policy":digest(reference) if fixed is not None else None}
    save_json(folder/"summary.json",summary)
    print(section,part,epoch,len(teacher.ids),[round(v["f1"],5) for v in data.values()],data["1"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("section")
    p.add_argument("epoch",type=int)
    p.add_argument("--part",choices=("validation","independent","gj","reserve"),default="validation")
    p.add_argument("--limit",type=int,default=0)
    p.add_argument("--device",choices=("wgpu","flex"),default="wgpu")
    p.add_argument("--origin",type=int,nargs=2,default=(0,0))
    a=p.parse_args()
    measure(a.root,a.section,a.epoch,a.part,a.limit,a.device,origin=tuple(a.origin))
