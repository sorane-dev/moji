"""Select one coherent, locally corrected set of masters for each recovered glyph."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from metrics import save_json
from motion_data import FOLDER
from motion_geometry import ContourSet,proposals,quantize
from motion_local import restrict
from motion_regularize import CONFIG
from motion_select import measure,native,store,write
from motion_source import SOURCE,samples
from prepare import digest

WEIGHT_GRID=(700,300,500,600,350,450,325,375,425,475,525,550,575,625,650,675)
ATTEMPTS=(
    ("aligned",0,0.),
    ("aligned",6,.65),
    ("close",6,.6),
    ("wide",6,.58),
    ("protected",4,.5),
    ("protected",3,.37),
)
MODELS={"dense":24,"spatial":26,"visible":26,"projected":26}
MIX={"dense":0.,"average":.5,"spatial":1.,"visible":None,"both":None,"projected":None,"matched":None}
PAIRS={"average":("dense","spatial"),"both":("spatial","visible"),"matched":("spatial","projected")}


def components(method):
    return PAIRS.get(method,(method,))


def adapt(data,*,grid=WEIGHT_GRID,attempts=ATTEMPTS):
    key,loops,pred=data
    loops,pred=native(loops,pred)
    item=ContourSet.read(loops)
    rejected=[]
    # Prefer a local, full-range correction before any uniform attenuation.
    for name,interval,limit in attempts:
        moves=(proposals(loops,pred,name) if not interval else
               restrict(item,loops,pred,name=name,limit=limit,interval=interval))
        q=quantize(moves)
        reason,info=measure(item,q,grid)
        if not reason:
            return key,dict(method=name,interval=interval,limit=limit,amount=1.,failed=rejected,**info),q
        rejected.append(reason)
    for amount in (.9,.8,.66,.5,.3,.16,.08):
        q=quantize(moves,amount)
        reason,info=measure(item,q,grid)
        if not reason:
            return key,dict(method=name,interval=interval,limit=limit,amount=amount,failed=rejected,**info),q
        rejected.append(reason)
    return key,dict(method="unchanged",amount=0.,failed=rejected),quantize(pred,0.)


def merged(root,method):
    if method not in PAIRS:
        yield from samples(root,method,MODELS[method])
        return
    for row,peer in zip(*(samples(root,name,epoch) for name,epoch in MODELS.items() if name in components(method)),strict=True):
        key,loops,pred=row
        if key!=peer[0] or any(not np.array_equal(a,t) or not np.array_equal(b,p)
                   for (a,b),(t,p) in zip(loops,peer[1],strict=True)):
            raise ValueError("mixed positions")
        yield key,loops,(pred+peer[2])*.5


def settings(root,method):
    return dict(method=method,inputs={k:digest(root/FOLDER/k/f"{SOURCE}-{e:03}/manifest.json")
            for k,e in MODELS.items() if k in components(method)},
            steps=list(WEIGHT_GRID),recipe=list(map(list,ATTEMPTS)),
            constraints={k:vars(v) for k,v in CONFIG.items()})


def build(root,name,method,workers):
    start=monotonic()
    folder=root/FOLDER/name
    folder.mkdir(exist_ok=True)
    stamp=settings(root,method)
    if not (folder/"index.json").exists():
        rows=[]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i,v in enumerate(pool.map(adapt,merged(root,method),chunksize=6),1):
                rows.append(v)
                if i%288==0:
                    print(name,i,Counter(q["method"] for _,q,_ in rows),round(monotonic()-start,1),flush=True)
        store(folder,rows,stamp)
    index=read(folder/"index.json")
    if index["settings"]!=stamp:
        raise ValueError("changed model or constraints")
    a=index["records"]
    print(name,len(a),Counter(v["method"] for v in a),Counter(v["amount"] for v in a),
          Counter(v.get("interval") for v in a),round(monotonic()-start,1),flush=True)
    if not (folder/"font.json").exists():
        selected=next(iter(stamp["inputs"]))
        write(root,folder,selected,MODELS[selected])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("name")
    p.add_argument("method",choices=list(MIX))
    p.add_argument("--workers",type=int,default=3)
    a=p.parse_args()
    build(a.root,a.name,a.method,a.workers)
