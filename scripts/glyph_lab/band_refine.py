"""Keep joints in register while improving a predicted group with image feedback."""
import json
import os
import subprocess

from prepare import ROOT

BINARY=ROOT/"target/release/examples/glyph_band"
STEPS=(4.,3.,2.,1.5,1.,.7,.5,.3,.2)


def project(positions,candidates,net,raw,deps,*,steps=STEPS,widths=False,threads=2):
    if len(candidates)!=len(positions) or raw.shape[1:]!=(128,128):
        raise ValueError("unaligned transfer requests")
    tasks=[]
    records=[]
    for i,values in enumerate(candidates):
        for row in values:
            band=net.entries[row["group"]]
            start=min(row["query"]["idx"])
            n=len(band["idx"])
            tasks.append(dict(target=positions[i],program=row["candidate"],start=start,end=start+n))
            records.append(row)
    optimize(positions,tasks,records,raw,deps,steps=steps,widths=widths,threads=threads)
    return [sorted(group,key=lambda v:-v["register"]["after"]) for group in candidates]


def optimize(positions,tasks,records,raw,deps,*,steps=STEPS,widths=True,threads=2):
    if len(tasks)!=len(records) or raw.shape[1:]!=(128,128) or threads<1:
        raise ValueError("invalid group request")
    if not tasks:
        return
    indices={int(k):j for j,k in enumerate(positions)}
    if len(indices)!=len(positions):
        raise ValueError("repeated registration target")
    jobs=[dict(v,target=indices[v["target"]]) for v in tasks]
    payload={"dependencies":deps,"targets":raw[list(positions)].reshape(len(positions),128*128).tolist(),"jobs":jobs,"steps":steps,"widths":widths}
    env={**os.environ,"RAYON_NUM_THREADS":str(threads)}
    result=json.loads(subprocess.check_output([BINARY],input=json.dumps(payload).encode(),env=env))
    for rec,res in zip(records,result,strict=True):
        rec["initial"]=rec["candidate"]
        rec["candidate"]=res.pop("program")
        rec["register"]=res
