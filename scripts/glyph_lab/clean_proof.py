"""Export a cleaned adaptive font, then score it on independently rendered targets."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from geometry_study import CACHE, selection
from comparison import read
from fusion_study import store
from metrics import save_json
from peer_bridge import GROUP, policy
from peer_request_study import report
from prepare import digest
from transfer_study import cohort


def run(root,budget,*,edge=False):
    src=f"safe{budget:03}"
    dest=f"clean{budget:03}"
    if edge:
        src,dest=dest,f"edge{budget:03}"
    folder=root/GROUP/"gj"
    old=read(folder/f"{src}.json")
    if old["config"]["selection"]!=policy(root)[1] or digest(folder/f"{src}.otf")!=old["font"]:
        raise ValueError("adaptive source mismatch")
    if (folder/f"{dest}.json").exists():
        raise FileExistsError(dest)
    if edge:
        from endpoint_fit import smooth
        data=folder/f"{src}.json.gz"
        if digest(data)!=old["paths"]:
            raise ValueError("changed source geometry")
        with gzip.open(data,"rt") as f:
            final,edits=smooth(json.load(f))
        token=digest(data)
    else:
        final,edits=selection(root,src)
        token=digest(root/CACHE/src/"audit.json")
    store(folder,dest,final)
    teacher,_=cohort(root,"gj")
    requested={int(k):np.asarray(v,dtype=int) for k,v in old["config"]["positions"].items()}
    otf=folder/f"{dest}.otf"
    doc,summary=report(teacher,final,requested,font=otf)
    revised=sorted(set(old["revised"])|set(edits))
    corrected=old["corrected"]
    summary.update(recovered=len(corrected),updated=len(set(revised+corrected)))
    doc.update(config=old["config"],corrected=corrected,revised=revised,stats=summary,
               paths=digest(folder/f"{dest}.json.gz"),font=digest(otf),
               inspected={"source":digest(folder/f"{src}.json"),
                          "trials":token,"fixes":edits})
    save_json(folder/f"{dest}.json",doc)
    print(dest,len(edits),summary,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("budget",type=int)
    parser.add_argument("--edge",action="store_true")
    args=parser.parse_args()
    run(args.root,args.budget,edge=args.edge)
