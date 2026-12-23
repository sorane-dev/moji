"""PNG-only interface for 13-grid recovery from a limited set of source views."""
from pathlib import Path

import numpy as np
import torch
from adaptive import ranking,ranking_csv
from panels_budget import cost_policy,allocate,unit_price
from panels_data import LEVELS
from panels_fit import fit,schedule
from panels_policy import predict
from panels_retry import revise
from peer_bridge import inputs

RETRY_LIMIT=.003


def choose(root,batch,src,prior,limit,*,pixels=False):
    if not isinstance(limit,(int,np.integer)) or limit<0:
        raise ValueError("request budget must be a non-negative integer")
    scores=predict(root,batch["paths"],src,prior)
    if pixels:
        scores=unit_price(scores,cost_policy(root)[0])
        ranks,n=allocate(scores,limit)
    else:
        if limit>scores.size:
            raise ValueError("more requests than views")
        ranks,n=ranking(scores),limit
    return ranks,scores,n


def acquire(root,files,src,out,count,only,*,pixels=False):
    from specimen import read_png
    names=[p.name for p in files]
    if len(src)!=len(names) or names!=sorted(set(names)):
        raise ValueError("glyph directories must be in unique lexical order")
    # Bound numerical reduction order across prediction and plan-only passes.
    threads=torch.get_num_threads()
    try:
        torch.set_num_threads(1)
        batch,moves,_,prior=inputs(root,src)
        ranks,scores,n=choose(root,batch,src,prior,count,pixels=pixels)
    finally:
        torch.set_num_threads(threads)
    which=schedule(ranks,n)
    ranking_csv(out/"requests.csv",names,ranks,scores,n,levels=LEVELS)
    if only:
        print(out/"requests.csv",n,"observations",sum(s*s*len(v) for s,v in which.items()),"pixels")
        return None
    measured=[{512:a} for a in src]
    for s,selected in which.items():
        for i in selected:
            measured[i][s]=read_png(Path(files[i])/f"{s}.png",s)
    partial,codes=fit(batch,measured)
    result,changes,_=revise(batch,partial,codes,measured,limit=RETRY_LIMIT)
    return result,np.where(changes[:,0],31000+changes[:,0],moves),measured
