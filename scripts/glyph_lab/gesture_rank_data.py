"""Generate candidate pens and independent render evidence for reranking.

Each pencil of alternatives is generated from endpoints, retained context and
scores alone. All candidate measurements use the guide in the OTHER font.
The scores against a pristine KAGE drawing are separate supervision arrays.
"""
import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from gesture_context import readout,scores
from gesture_data import GROUP,TAGS,read_data
from gesture_eval import independent,read_scores
from gesture_net import FOLDS,family,split
from gesture_shape import replace,substitute
from metrics import save_json
from outline import compile_otf
from prepare import digest
from quality import SIZES,metrics
from scale_data import teach
from scipy.special import logsumexp,softmax
from terminal_data import source

NAME="alternatives"
NETWORKS=("shape-paired-0","shape-paired-1")
BINARY="binary-paired-0"
FOREST="forest-paired-0"
PARTS=("gj","validation","peer","test","confirm","reserve512")
BLOCK=48
STRIDE=300


def fold_scores(root,model,fold,meta,check):
    path=root/GROUP/model/f"fold{fold}"/"gj.f32"
    width=2 if model==BINARY else len(TAGS)+2
    x=np.fromfile(path,"<f4").reshape(len(meta),width).astype(float)
    if model==BINARY:
        z=x[np.arange(len(meta)),family(meta)][:,None]
    else:
        z=np.column_stack([logsumexp(x[:,1:len(TAGS)],axis=1)-x[:,0],
                           x[:,:len(TAGS)],.5+.2*x[:,-2],x[:,-1]/7.])
    hold=meta[:,2]==fold
    if not np.array_equal(z[hold],check[hold]) or not np.isfinite(z).all():
        raise ValueError("non-reproducible out-of-fold scores")
    return z


def sources(root,part,meta,v,names,fold):
    ids,z,h,p=readout(root,part,fold)
    priors={}
    local={}
    for key in (FOREST,*NETWORKS,BINARY):
        prior,held=read_scores(root,key)
        priors[key]=prior[part][ids]
        if part=="gj" and key!=FOREST:
            local[key]=fold_scores(root,key,fold,meta,held["gj"])[ids]
    context=scores(z,h)
    if part=="gj":
        # Source-only learners are auxiliary here. The adapted GPU models
        # saw the same fit group as the neighbours, excluding tune + query.
        observed=local
        d=read(root/"omission/data.json")
        _,val,hold=split(meta,v,fold)
        if not np.all(hold[ids]|(meta[ids,2]==(fold+1)%FOLDS)):
            raise ValueError("training data in out-of-fold scores")
        roles=np.where(val[ids]&np.array(d["valid"])[meta[ids,0].astype(int)],1,
                 np.where(hold[ids]&v[ids],2,0))
    else:
        observed=priors
        if part=="peer":
            cal,test,_=independent((meta,v,names))
            roles=np.where(cal[ids],1,np.where(test[ids],2,0))
        else:
            roles=v[ids].astype(int)*(1 if part=="validation" else 2)
    first,second=(observed[k] for k in NETWORKS)
    values=np.stack([context,first,second,priors[FOREST],priors[NETWORKS[0]]],1)
    keep=roles>0
    return ids[keep],roles[keep],values[keep],h[keep],p[keep],observed[BINARY][keep,0]


def build_options(pen,z,h,prototype,score,local):
    # Always include the unchanged line. No other field of the original
    # programme may enter this function after replacement by a chord.
    if pen!=replace(pen,0,.5,0.):
        raise ValueError("input must be a neutral chord")
    pieces=pen.split(":")
    x,y,u,v=map(float,(*pieces[3:5],*pieces[-2:]))
    length=np.hypot(u-x,v-y)
    prob=softmax(z[:,1:-2],axis=1)
    controls=z[:, -2:]
    weight=np.array([.54,.23,.23,0.,0.] if local else [.40,.16,.16,.28,0.])
    avg=weight@prob
    tags=np.argsort(-avg[1:],kind="stable")+1
    best=np.argmax(prob[:,1:],axis=1)+1
    major=int(tags[0])
    collection={}
    def add(k,ctrl,flag):
        k=int(k)
        t,b=map(float,ctrl)
        if k<3:
            t,b=.5,0.
        candidate=replace(pen,k,t,b)
        if candidate is None:
            return
        if candidate in collection:
            collection[candidate][3][flag]=1.
            return
        data=[0.]*9
        data[flag]=1.
        collection[candidate]=[k,t,b,data]
    add(0,(.5,0.),0)
    add(major,h[major],1)
    add(best[0],h[best[0]],2)
    add(best[1],controls[1],3)
    add(best[2],controls[2],4)
    add(best[3],controls[3],5)
    center=weight@controls
    add(major,center,6)
    add(tags[1],h[tags[1]],7)
    if prototype[-1]>.5:
        add(prototype[0],prototype[1:3],8)
    # Test the variation to which the centreline is most sensitive.
    if major>=3:
        for delta in (-1.4,1.4):
            t,b=h[major]
            add(major,(t,b+delta/length),1)
    options=[]
    for candidate,(k,t,b,support) in collection.items():
        delta=(np.array([t,b])-controls)*length
        inputs=[x,y,u,v,u-x,v-y,length,(v-y)/length,(u-x)/length,
          float(len(collection)),score,*z[:,0],*prob[:,0],*avg,float(k),t,b,b*length,
          avg[k],*(np.arange(len(TAGS))==k),*support,*prob[:,k],
          *delta.ravel(),*np.linalg.norm(delta,axis=1),float(prototype[0]==k),prototype[3]]
        options.append((candidate,k,inputs))
    return options


def detection(z,probability,local):
    # Independent of tag identities. Different learners have different
    # temperature, so combine clipped log-odds instead of raw probabilities.
    w=np.array([.60,.09,.09,0.,0.,.08] if local else [.45,.08,.08,.34,0.,.05])
    return np.column_stack((z[:,:,0],probability)).clip(-7,7)@w

def signal(guide,base,new):
    change=new!=base
    if not change.any():
        return [0.]*12
    a=guide[change].astype(float)/255.
    b=base[change].astype(float)/255.
    c=new[change].astype(float)/255.
    d=c-b
    scale=max(np.abs(d).sum(),.1)
    support=np.abs(a-b)-np.abs(a-c)
    return [scale,(c-b).sum()/scale,support.sum(),support.sum()/scale,
        np.sum((a-b)**2-(a-c)**2)/scale,np.sum(d*(a-b))/scale,
        np.sum(np.maximum(support,0.))/scale,np.sum(np.minimum(support,0.))/scale,
        np.sum(d*(a-.5))/scale,np.sum((d>0)*support)/scale,np.sum((d<0)*support)/scale,
        np.sum(((b>=.5)!=(a>=.5)).astype(int)-((c>=.5)!=(a>=.5)).astype(int))/scale]


def supervision(proof,base,q,tag,expected,leak):
    iou=np.mean([m["iou"] for m in proof])
    passed=not any(m["changed"] for m in proof) and not leak
    return [int(passed),iou,int(tag==expected),
        int(any(m["lost"] for m in proof)),sum(m["changed"] for m in proof),int(base==q)]


def compile_set(rows,programs,deps,font,meta,all_options):
    refs=[]
    inputs=[]
    positions=[]
    for idx,options in all_options:
        row=meta[idx]
        gid,k=map(int,row[:2])
        refs.append(rows[gid])
        program=programs[gid]
        positions.append(len(inputs))
        inputs.append(program)
        inputs.extend(substitute(program,k,q) for q,_,_ in options)
    planes,_,over=compile_otf({"glyphs":inputs,"dependencies":deps,"weight":400},SIZES)
    master=Master(font,refs)
    guides={s:teach(master,s) for s in SIZES}
    x=[]; targets=[]; allowed=[]
    for j,(idx,options) in enumerate(all_options):
        pos=positions[j]
        # All features come from the guide and the candidate / chord rasters.
        # The compiled true pen at pos is touched only for Y and clip checks.
        clipped=any(pos+1 in over[s] for s in SIZES)
        for col,(q,tag,prior) in enumerate(options):
            at=pos+1+col
            leak=any(at+1 in over[s] for s in SIZES)
            feats=[]
            for s in SIZES:
                feats.extend(signal(guides[s][j],planes[s][pos+1],planes[s][at]))
            x.append([*prior,*feats,float(leak)])
            allowed.append(not clipped)
            truth=[metrics(planes[s][pos],planes[s][at]) for s in SIZES]
            targets.append(supervision(truth,options[0][0],q,tag,int(meta[idx,7]),leak))
    return x,targets,allowed


def configuration(root,part,fold):
    folder=root/GROUP
    files={key:digest(folder/key/"result.json") for key in (FOREST,*NETWORKS,BINARY)}
    if part=="gj":
        for key in (*NETWORKS,BINARY):
            files[key+"/local"]=digest(folder/key/f"fold{fold}/gj.f32")
    return {"config":files,"cohort":digest(folder/part/"data.json"),"part":part,"fold":fold,
            "context":digest(folder/"neighbours"/("gj.json" if part=="gj" else "control.json")),
            "schema":1,"sizes":list(SIZES)}


def generate(root,part,fold,limit=None):
    start=monotonic()
    folder=root/GROUP/NAME/(f"gj{fold}" if part=="gj" else part)
    if limit:
        folder=folder.parent/(folder.name+"-pilot")
    folder.mkdir(parents=True,exist_ok=True)
    config=configuration(root,part,fold)
    _,meta,v,names=read_data(root,part)
    rows,lines,deps,font=source(root,part)
    if [r["id"] for r in rows]!=names:
        raise ValueError("unordered references")
    ids,roles,values,h,p,logit=sources(root,part,meta,v,names,fold)
    quality=detection(values,logit,part=="gj")
    if limit:
        ids=ids[:limit]
        roles=roles[:limit]
        quality=quality[:limit]
    print(part,fold,"rows",len(ids),"cal/test",np.bincount(roles),flush=True)
    counts=[]
    for begin in range(0,len(ids),STRIDE):
        end=min(begin+STRIDE,len(ids))
        dest=folder/f"s{begin:05}.npz"
        key=dest.with_suffix(".json")
        if key.exists():
            if read(key)!={"config":config,"digest":digest(dest)}:
                raise ValueError("stale candidate cache")
            counts.append(digest(dest))
            continue
        xs=[];ys=[];ok=[];owner=[];pens=[];tags=[]
        for j in range(begin,end,BLOCK):
            plans=[]
            for i in range(j,min(j+BLOCK,end)):
                idx=ids[i]
                gid,k=map(int,meta[idx,:2])
                chord=replace(lines[gid].split("$")[k],0,.5,0.)
                options=build_options(chord,values[i],h[i],p[i],logit[i],part=="gj")
                plans.append((idx,options))
                for q,t,_ in options:
                    owner.append(idx)
                    pens.append(q)
                    tags.append(t)
            x,y,allowed=compile_set(rows,lines,deps,font,meta,plans)
            xs.extend(x);ys.extend(y);ok.extend(allowed)
        if not np.isfinite(xs).all() or not np.isfinite(ys).all():
            raise ValueError("incomplete alternative")
        np.savez(dest,ids=ids[begin:end],roles=roles[begin:end],alert=quality[begin:end],owner=owner,
            pen=pens,tags=tags,features=np.asarray(xs,np.float32),outcomes=np.asarray(ys,np.float32),ok=ok)
        counts.append(digest(dest))
        save_json(key,{"config":config,"digest":counts[-1]})
        print(part,fold,end,len(ids),len(pens),round(monotonic()-start,1),flush=True)
    save_json(folder/"manifest.json",{"config":config,"blocks":counts,"n":len(ids)})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=PARTS)
    p.add_argument("--fold",type=int,choices=range(FOLDS))
    p.add_argument("--limit",type=int)
    a=p.parse_args()
    if (a.part=="gj")!=(a.fold is not None):
        p.error("specify a fold only for GJ")
    generate(a.root,a.part,a.fold,a.limit)
