"""Confirm an activation with a second disjointly calibrated learner.

Every GJ character is absent from TWO fits, one in its query fold and one
in the next-fold validation slot. Reverse the two withheld roles for a
confirmation. The second selector's threshold comes from the other fold,
never from the query or from labels on marked strokes.
"""
from collections import Counter
import argparse
from pathlib import Path
import numpy as np
from comparison import read
from gesture_context import readout,scores
from gesture_data import GROUP,read_data
from gesture_net import FOLDS,family
from gesture_eval import read_scores,NAMES
from gesture_otf import evaluate
from gesture_rank import LABEL,calibrate
from gesture_rank_data import fold_scores,NETWORKS,BINARY,detection
from gesture_shape import substitute
from metrics import save_json
from prepare import digest
from terminal_data import source
from variant_controls import first,check

NAME="confirmed"


def ballots(root,meta):
    m,v,names=meta
    validated=np.asarray(read(root/"omission/data.json")["valid"])[m[:,0].astype(int)]
    truth=v&validated&(m[:,-1]==0)
    source={key:read_scores(root,key)[1]["gj"] for key in (*NETWORKS,BINARY)}
    result=np.full((len(m),2),np.nan)
    choice=np.full((len(m),2),-1)
    book=[]
    for k in range(FOLDS):
        ids,z,h,_=readout(root,"gj",k)
        first,second,binary=[fold_scores(root,key,k,m,source[key])[ids] for key in source]
        context=scores(z,h)
        # The two last logits have zero weight on GJ. Avoid importing any
        # prior score (or any colleague's result) during confirmation.
        values=np.stack([context,first,second,context,context],1)
        q=detection(values,binary[:,0],True)
        tag=np.argmax(z[:,1:],axis=1)+1
        table={"ids":ids,"alert":q}
        for slot in range(2):
            hold=(k+slot)%FOLDS
            group=m[ids,2]==hold
            tuning=truth&(m[:,2]==((k+1-slot)%FOLDS))
            if set(m[ids[group],0])&set(m[tuning,0]):
                raise ValueError("secondary confirmation leakage")
            cuts=calibrate(table,m,tuning)
            threshold=np.array([r["cut"] for r in cuts])[family(m[ids])]
            index=ids[group]
            result[index,slot]=(q-threshold)[group]
            choice[index,slot]=tag[group]
            book.append({"train_excludes":[k,(k+1)%FOLDS],"test":hold,"cutoffs":cuts})
    if not np.isfinite(result).all() or (choice<=0).any():
        raise ValueError("missing paired assessments")
    return result,choice,book


def decide(row,margins,tags,mode):
    if not row["modified"]:
        return False
    if mode=="paired":
        return bool(np.min(margins)>0)
    if mode=="agreement":
        return bool(np.min(margins)>0 and tags[0]==tags[1])
    if mode=="terminal":
        return bool(row["flat"].split(":")[1:3]==["0","0"])
    if mode=="combined":
        return bool(np.min(margins)>0 and row["flat"].split(":")[1:3]==["0","0"])
    raise ValueError("unsupported confirmation mode")


def assess(root):
    path=root/GROUP/LABEL/"ranking-gj.json"
    data=read(path)
    folder=root/GROUP/NAME
    folder.mkdir(exist_ok=True)
    meta=read_data(root,"gj")[1:]
    margins,tags,book=ballots(root,meta)
    lookup={(int(row[0]),int(row[1])):j for j,row in enumerate(meta[0])}
    outcomes={}
    for mode in ("paired","agreement","terminal","combined"):
        examples=[];queries=[]
        for r in data["records"]+data["potential"]:
            idx=lookup[(r["i"],r["pen"])]
            if bool(margins[idx,0]>0)!=r["activated"]:
                raise ValueError("inconsistent initial trigger")
            use=decide(r,margins[idx],tags[idx],mode)
            row=dict(r,modified=use,predicted=r["predicted"] if use else r["flat"],
                margins=margins[idx].tolist(),families=tags[idx].tolist())
            (queries if r["flag"] else examples).append(row)
        stats={}
        for key in NAMES:
            group=[r for r in examples if r["group"]==key]
            intact=[r for r in group if not r["positive"]]
            neutral=[r for r in intact if r["flat"].split(":")[1:3]==["0","0"]]
            stats[key]={"eligible":len({r["id"] for r in intact}),"false":len({r["id"] for r in intact if r["modified"]}),
                "natural":len({r["id"] for r in neutral}),"natural_false":len({r["id"] for r in neutral if r["modified"]}),
                "positive":sum(r["positive"] for r in group),"modified":sum(r["positive"] and r["modified"] for r in group),
                "queries":sum(r["group"]==key and r["modified"] for r in queries)}
        outcomes[mode]=stats
        print(mode,stats,flush=True)
        save_json(folder/f"{mode}.json",{"source":digest(path),"mode":mode,"calibration":book,
            "stats":stats,"records":examples,"potential":queries})
    save_json(folder/"summary.json",outcomes)


def prove(root,mode):
    folder=root/GROUP/NAME
    src=folder/f"{mode}.json"
    doc=read(src)
    rows,lines,deps,_=source(root,"gj")
    for r in doc["records"]:
        if rows[r["i"]]["id"]!=r["id"] or lines[r["i"]].split("$")[r["pen"]]!=r["original"]:
            raise ValueError("mismatched control")
    evaluate(folder/f"otf-{mode}.json","gj",mode,digest(src),lines,deps,doc["records"])


def candidates(root,mode):
    folder=root/GROUP/NAME
    src=folder/f"{mode}.json"
    doc=read(src)
    rows,lines,_,_=source(root,"gj")
    picks=[]
    for row in doc["potential"]:
        i=row["i"];k=row["pen"]
        line=lines[i]
        if rows[i]["id"]!=row["id"] or line.split("$")[k]!=row["original"]:
            raise ValueError("stale edit suggestion")
        for suggestion in row["options"]:
            q=suggestion["candidate"]
            candidate=substitute(line,k,q)
            if line==candidate:
                continue
            picks.append({"id":row["id"],"master":i,"original":line,"candidate":candidate,"pen":k,
                "prior":[row["original"]],"new":q,"kind":"gesture","approved":False,"cursive":False,
                "qualified":row["modified"] and row["predicted"]==q,"score":suggestion["score"],
                "model":NAME,"group":"unreviewed","flag":row["flag"],"margins":row["margins"]})
    home=folder/(mode+"-candidates")
    spec={"model":digest(src),"version":1}
    print("candidates",len(picks),sum(r["qualified"] for r in picks),flush=True)
    first(root,home,spec,picks)
    records=check(root,home,spec,create=True)
    print("regional",Counter((r["qualified"],r["evidence"]["supported"],r["variation"]["legacy"]["p1_count"]) for r in records),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("task",choices=("assess","candidates","prove"))
    p.add_argument("--mode",choices=("paired","agreement","terminal","combined"),default="paired")
    a=p.parse_args()
    if a.task=="assess":
        assess(a.root)
    else:
        (candidates if a.task=="candidates" else prove)(a.root,a.mode)
