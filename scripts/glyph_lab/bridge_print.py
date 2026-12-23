"""Conservative zoom preflight for the sparse CFF route, without a new image.

Use only the candidate font's own contours and their re-renderings. The
original masters enter after selection, when the tested full font is scored.
"""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from canvas_fit import raw_font
from comparison import read
from dense_fit import emit
from dense_study import DENSE
from fusion_study import store
from metrics import save_json
from peer_bridge import GROUP,policy
from peer_request_study import report
from preflight import CHECK,PANELS,improve,pack
from prepare import digest
from press_study import SIZES,sweep
from transfer_study import cohort

LABEL="ask-print"


def restore(batch,failed):
    paths=list(batch["paths"])
    edits={}
    for i,issues in sorted(failed.items()):
        path=paths[i]
        obs=emit(pack([path]),PANELS,DENSE,False)[0]
        replacement,info=improve(path,obs,issues)
        edits[i]=info
        paths[i]=replacement
        print("restored",i,info["change"],info["loss"],flush=True)
    return pack(paths),edits


def check(batch,*,full=False):
    import io
    failed=sweep(io.BytesIO(raw_font(batch)),len(batch["paths"]),sizes=SIZES if full else CHECK)
    return restore(batch,failed)


def run(root,budget,full):
    folder=root/GROUP/"gj"
    key=f"q{budget:03}"
    dest=f"safe{budget:03}"
    input_doc=read(folder/f"{key}.json")
    source=folder/f"{key}.otf"
    path=folder/f"{key}.json.gz"
    token=policy(root)[1]
    if digest(path)!=input_doc["paths"] or input_doc["config"]["selection"]!=token or digest(source)!=input_doc["font"]:
        raise ValueError("inconsistent preflight input")
    with gzip.open(path,"rt") as f:
        batch=json.load(f)
    n=len(batch["paths"])
    if source.read_bytes()!=raw_font(batch):
        raise ValueError("unexpected zoom-test input")
    where=root/"stability"/(f"bridge{budget}" if full else f"early{budget}")
    failures=sweep(str(source),n,where,digest(source),sizes=SIZES if full else CHECK)
    final,fixes=restore(batch,failures)
    if (folder/f"{dest}.json").exists():
        raise FileExistsError(dest)
    store(folder,dest,final)
    # No validation outcome was available to restore().
    teacher,_=cohort(root,"gj")
    requested={int(k):np.asarray(v,dtype=int) for k,v in input_doc["config"]["positions"].items()}
    otf=folder/f"{dest}.otf"
    doc,summary=report(teacher,final,requested,font=otf)
    revised=sorted(set(input_doc["revised"])|set(fixes))
    corrected=input_doc["corrected"]
    summary.update(recovered=len(corrected),updated=len(set(revised+corrected)))
    doc.update(config=input_doc["config"],corrected=corrected,revised=revised,stats=summary,
               paths=digest(folder/f"{dest}.json.gz"),font=digest(otf),
               inspected={"source":digest(folder/f"{key}.json"),"sizes":list(SIZES if full else CHECK),
                 "fixes":fixes})
    save_json(folder/f"{dest}.json",doc)
    print(dest,len(fixes),summary,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("budget",type=int)
    parser.add_argument("--full",action="store_true")
    args=parser.parse_args()
    run(args.root,args.budget,args.full)
